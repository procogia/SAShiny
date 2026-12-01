"""Tests for the in-session PROC PYTHON engine (spec §6.5, §6.6; #128).

A test-only fake stands in for the ``SAS`` object PROC PYTHON injects. Like the
real callback, its ``submit`` returns nothing: the engine routes the log and the
listing to WORK files with ``PROC PRINTTO`` / ``ODS HTML5`` and reads them back.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import sashiny
from _repo import repo_root
from fakesas import FakeSAS
from sashiny.engines.procpython import DEAD_MESSAGE, RESET_REFUSED

FIX = repo_root() / "spec" / "fixtures" / "contracts" / "valid"
_LISTING = re.compile(
    r"proc sql noprint; select count\(\*\) into :_sashiny_listing.*?ods listing close;\n"
    r"|%if &_sashiny_listing.*?%end;\n%symdel _sashiny_listing / nowarn;",
    re.DOTALL,
)
_PRINTTO = re.compile(r'proc printto log="([^"]+)" new; run;')
_ODS = re.compile(r'ods html5 \(id=sashiny\) file="([^"]+)"[^;]*; ods graphics on / outputfmt=png;')


class FakeCallback:
    """The PROC PYTHON ``SAS`` object: submit writes files, sd2df/df2sd take ``lib.mem``."""

    def __init__(self, work: Path, inner: FakeSAS | None = None, delay: float = 0) -> None:
        self.work = work
        self.inner = inner or FakeSAS()
        self.delay = delay
        self.submitted: list[str] = []
        self.symbols: dict[str, str] = {}

    def submit(self, code: str) -> None:
        self.submitted.append(code)
        if "%let _sashiny_work=" in code:
            self.symbols["_sashiny_work"] = str(self.work)
            return
        if "SASHINY-BEGIN run=" in code and self.delay:
            time.sleep(self.delay)
        log = _PRINTTO.search(code)
        lst = _ODS.search(code)
        body = code
        for pat in (_PRINTTO, _ODS):
            body = pat.sub("", body)
        for tail in ("ods html5 (id=sashiny) close;", "proc printto; run;"):
            body = body.replace(tail, "")
        body = _LISTING.sub("", body)
        body = body.strip()
        out = self.inner.submit(body, results="HTML" if lst else "TEXT")
        if "SASHINY-PATH=" in body:
            out["LOG"] = out["LOG"].replace("/sas/work", str(self.work))
        if log:
            Path(log.group(1)).write_text(out.get("LOG", ""), encoding="utf-8")
        if lst:
            Path(lst.group(1)).write_text(out.get("LST", ""), encoding="utf-8")

    def symget(self, name: str) -> str:
        return self.symbols[name]

    def sd2df(self, name: str) -> Any:
        m = re.match(r"(\w+)\.(\w+)(?:\((.*)\))?$", name)
        assert m is not None
        opts: dict[str, Any] = {}
        if m.group(3):
            obs = re.search(r"obs=(\d+)", m.group(3))
            keep = re.search(r"keep=(.+)$", m.group(3))
            if obs:
                opts["obs"] = int(obs.group(1))
            if keep:
                opts["keep"] = keep.group(1).strip()
        return self.inner.sd2df(m.group(2), m.group(1), dsopts=opts or None)

    def df2sd(self, df: pd.DataFrame, name: str) -> None:
        lib, mem = name.split(".", 1)
        self.inner.df2sd(df, mem, lib, {})


def _contract(name: str, **run: Any) -> sashiny.Contract:
    contract = sashiny.load(FIX / name / "contract.sashiny.yml")
    if run:
        contract.data["run"] = {**(contract.data.get("run") or {}), **run}
    return contract


def test_requires_a_sas_object() -> None:
    with pytest.raises(TypeError, match="PROC PYTHON"):
        sashiny.connect_in_session(None)


def test_licence_acknowledgement_is_required(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("SASHINY_LICENSE_ACK", raising=False)
    cb = FakeCallback(tmp_path)
    eng = sashiny.connect_in_session(cb, own_session=True)
    res = eng.run(_contract("minimal"), {})
    assert res.status == "error"
    assert res.metadata["engine_error"].startswith("SAS licence not acknowledged")
    assert cb.submitted == []


def test_reset_work_needs_own_session(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path)
    eng = sashiny.connect_in_session(cb, license_ack=True)
    res = eng.run(_contract("minimal"), {})
    assert res.status == "error"
    assert res.metadata["engine_error"] == RESET_REFUSED
    assert cb.submitted == []


def test_run_without_reset_in_a_shared_session(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path)
    eng = sashiny.connect_in_session(cb, license_ack=True)
    res = eng.run(_contract("minimal", reset_work=False), {})
    assert res.status == "success", res.metadata
    assert res.metadata["engine"] == "procpython"
    assert res.metadata["backend"] == "in-session"
    assert not any("kill" in c for c in cb.submitted)
    assert not list(tmp_path.glob("_sashiny_*")), "temporary log/listing files are removed"


def test_own_session_runs_the_reset_and_reads_the_log(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path, FakeSAS(program_log="WARNING: Something odd."))
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    res = eng.run(_contract("minimal"), {})
    assert res.status == "warning"
    assert "WARNING: Something odd." in res.log
    assert any("proc datasets library=work kill" in c.lower() for c in cb.submitted)
    main = next(c for c in cb.submitted if "SASHINY-BEGIN run=" in c)
    assert main.startswith("proc sql noprint; select count(*) into :_sashiny_listing")
    assert 'ods html5 (id=sashiny) file="' in main
    assert f'gpath="{tmp_path}"' in main
    lines = main.rstrip().splitlines()
    assert lines.index("ods listing close;") < lines.index(
        next(x for x in lines if "printto log=" in x)
    )
    assert lines[-4:] == [
        "ods html5 (id=sashiny) close;",
        "proc printto; run;",
        "%if &_sashiny_listing > 0 %then %do; ods listing; %end;",
        "%symdel _sashiny_listing / nowarn;",
    ]


def test_error_in_log_is_an_error(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path, FakeSAS(program_log="ERROR: Variable X not found.", syscc=8))
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    assert eng.run(_contract("minimal"), {}).status == "error"


def test_invalid_values_never_reach_sas(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path)
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    res = eng.run(_contract("numeric"), {"min_msrp": 999999, "ratio": 0.5})
    assert res.status == "error"
    assert {i["code"] for i in res.metadata["issues"]} == {"V003"}
    assert not any("SASHINY-BEGIN" in c for c in cb.submitted)


def test_tables_are_collected(tmp_path: Path) -> None:
    contract = sashiny.load(FIX / "outputs" / "contract.sashiny.yml")
    tables = [o for o, s in contract.data["outputs"].items() if s["type"] == "table"]
    if not tables:
        pytest.skip("fixture has no table output")
    ref = contract.data["outputs"][tables[0]]["from"]
    lib, mem = ref.split(".", 1) if "." in ref else ("WORK", ref)
    frame = pd.DataFrame({"origin": ["Asia", "USA"], "mean_msrp": [1.0, 2.0], "hp": [1.0, 2.0]})
    inner = FakeSAS({(lib.upper(), mem.upper()): frame})
    cb = FakeCallback(tmp_path, inner)
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    res = eng.run(contract, {})
    value = res.outputs[tables[0]]
    assert "error" not in value, value
    assert len(value["rows"]) == 2


def test_timeout_stops_the_engine(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path, delay=2.0)
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    res = eng.run(_contract("minimal", timeout_seconds=1), {})
    assert res.status == "error"
    assert res.metadata["engine_error"].startswith("run exceeded timeout_seconds")
    again = eng.run(_contract("minimal"), {})
    assert again.metadata["engine_error"] == DEAD_MESSAGE


def test_close_never_ends_the_parent_session(tmp_path: Path) -> None:
    cb = FakeCallback(tmp_path)
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    eng.run(_contract("minimal"), {})
    eng.close()
    assert not cb.inner.ended


def test_public_entry_points_accept_it_but_pools_do_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eng = sashiny.connect_in_session(FakeCallback(tmp_path), license_ack=True, own_session=True)
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    from sashiny.engines.base import check_engine  # noqa: PLC0415

    assert check_engine(eng) is eng
    with pytest.raises(TypeError, match="cannot be pooled"):
        sashiny.Pool(eng)


def test_work_file_access_goes_through_the_adapter(tmp_path: Path) -> None:
    """Every WORK file read and delete goes through the adapter (the saspy bridge relies on it)."""
    from sashiny.engines.procpython import ProcPythonEngine, _InSessionSAS  # noqa: PLC0415

    seen: dict[str, list[Path]] = {"read": [], "remove": []}

    class Recording(_InSessionSAS):
        def _read(self, path: Path) -> str:
            seen["read"].append(path)
            return super()._read(path)

        def _remove(self, path: Path) -> None:
            seen["remove"].append(path)
            super()._remove(path)

    class Engine(ProcPythonEngine):
        adapter = Recording

    res = Engine(FakeCallback(tmp_path), license_ack=True, own_session=True).run(
        _contract("minimal"), {}
    )
    assert res.status == "success", res.metadata
    assert seen["read"]
    assert all(p.parent == tmp_path for p in seen["read"] + seen["remove"])
    assert not list(tmp_path.glob("_sashiny_*"))


def test_uploaded_date_columns_become_sas_dates(tmp_path: Path) -> None:
    """The callback's df2sd writes datetimes; the engine converts date columns as saspy does."""
    cb = FakeCallback(tmp_path)
    eng = sashiny.connect_in_session(cb, license_ack=True, own_session=True)
    res = eng.run(_contract("dataset"), {}, uploads={"adsl": True})
    assert res.status == "success", res.metadata
    step = next(c for c in cb.submitted if "datepart(" in c)
    assert "data work.adsl; set work.adsl;" in step
    assert "'TRTSDT'n = datepart('TRTSDT'n); format 'TRTSDT'n E8601DA.;" in step
    assert "'AGE'n" not in step
