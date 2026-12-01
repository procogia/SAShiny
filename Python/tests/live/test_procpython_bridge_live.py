"""The PROC PYTHON engine on real SAS through a saspy bridge (#128; opt-in).

There is no SAS system with PROC PYTHON to test on, so ``saspy_bridge`` drives
the unchanged in-session engine over a saspy session: the engine's own SAS code
(log capture with ``PROC PRINTTO``, the ``ODS HTML5`` listing, the §6.2 reset,
uploads, downloads) runs on real SAS, and the callback returns no log, as in
PROC PYTHON. Each result is compared with the saspy engine on another session.
See ``saspy_bridge`` for what the bridge cannot check.

Run it from ``Python/`` (ODA needs Java):

    SASHINY_LIVE=1 SASHINY_PROFILE=oda uv run --extra saspy --extra upload \\
        pytest tests/live/test_procpython_bridge_live.py -v
"""

from __future__ import annotations

import base64
import csv
import io
import re
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import _connect
from saspy_bridge import BridgedProcPythonEngine, connect_bridged

import sashiny
from _repo import repo_root
from demo_scenarios import check_result, load_scenarios
from sashiny.engines.procpython import DEAD_MESSAGE, RESET_REFUSED

pytestmark = pytest.mark.live

SCENARIOS = load_scenarios()
# The forecasting program redirects its own log (PROC PRINTTO, to check model
# convergence) and then resets it, which ends the engine's log capture: the end
# marker goes to the job log, so the run is an error, never a silent success.
# SAShiny never changes a user's program (§6.3), so this is a known in-session limit.
OWN_PRINTTO = pytest.mark.xfail(
    strict=True, reason="program resets PROC PRINTTO, which ends the in-session log capture"
)
SCENARIO_PARAMS = [
    pytest.param(s, id=s.id, marks=OWN_PRINTTO if s.id.startswith("forecasting") else ())
    for s in SCENARIOS
]
FIX = repo_root() / "spec" / "fixtures" / "contracts" / "valid"
TODAY = date(2026, 11, 11)
FIXTURE_UPLOADS = {"dataset": {"adsl": True}}  # True selects the input's sample file
FIXTURE_VALUES = {"dates": {"cutoff": "2026-11-01", "period": ["2026-01-01", "2026-06-30"]}}


@pytest.fixture(scope="module")
def bridge_session() -> Iterator[Any]:
    """A saspy session of its own, standing in for the SAS job of PROC PYTHON."""
    engine = _connect()
    yield engine._session()
    engine.close()


@pytest.fixture(scope="module")
def inside(bridge_session: Any) -> BridgedProcPythonEngine:
    """The in-session engine in a job that exists only for these runs."""
    return connect_bridged(bridge_session, own_session=True)


def _tables(result: sashiny.Result) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for oid, value in result.outputs.items():
        if isinstance(value, dict) and "rows" in value:
            out[oid] = value["rows"]
        elif isinstance(value, dict) and isinstance(value.get("sashiny"), dict):
            out[oid] = value["sashiny"].get("rows")
    return out


def _shape(value: Any) -> Any:  # noqa: PLR0911 - one return per kind of output
    """What must match between engines, without timestamps or image bytes."""
    if isinstance(value, list):
        if value and isinstance(value[0], dict) and "mime" in value[0]:
            return ("graphs", len(value), sorted({p["mime"] for p in value}))
        if value and isinstance(value[0], dict) and "level" in value[0]:
            return ("log", bool(value))
    if isinstance(value, dict):
        if "data" in value and "filename" in value:
            return ("download", value["filename"])
        if "rows" in value:
            return ("table", value.get("columns"), value["rows"], value.get("total_rows"))
        if {"sas", "sashiny"} <= set(value):
            return ("paired", _shape(value["sas"]), _shape(value["sashiny"]))
        if "error" in value:
            # Each session has its own WORK folder; the rest of the message must match.
            return ("error", re.sub(r"/\S*SAS_work\S*?/(?=\w+\.\w+$)", "<WORK>/", value["error"]))
    if isinstance(value, str):
        return ("html", "<html" in value.lower())
    return ("other", type(value).__name__)


def _csv_rows(value: dict[str, str]) -> list[list[str]]:
    data = base64.b64decode(value["data"]).decode("utf-8")
    return list(csv.reader(io.StringIO(data)))


def _assert_parity(inner: sashiny.Result, outer: sashiny.Result, label: str) -> None:
    assert inner.status == outer.status, (label, inner.metadata.get("engine_error"))
    assert sorted(inner.outputs) == sorted(outer.outputs), label
    for oid, value in outer.outputs.items():
        assert _shape(inner.outputs[oid]) == _shape(value), (label, oid)
        if isinstance(value, dict) and str(value.get("filename", "")).endswith(".csv"):
            assert _csv_rows(inner.outputs[oid]) == _csv_rows(value), (label, oid)
    assert inner.metadata.get("program_sha256") == outer.metadata.get("program_sha256"), label
    assert inner.metadata["backend"] == "in-session"


# --- parity with the saspy engine ---------------------------------------------------


@pytest.mark.parametrize("scenario", SCENARIO_PARAMS)
def test_demo_scenario_matches_saspy(
    scenario: Any, inside: BridgedProcPythonEngine, live_engine: sashiny.SaspyEngine
) -> None:
    contract = scenario.load()
    inner = inside.run(contract, scenario.values, today=TODAY, uploads=scenario.uploads)
    problems = check_result(inner, contract, scenario)
    assert not problems, f"{scenario.title}:\n  " + "\n  ".join(problems)
    outer = live_engine.run(contract, scenario.values, today=TODAY, uploads=scenario.uploads)
    _assert_parity(inner, outer, scenario.id)


@pytest.mark.parametrize("name", ["minimal", "outputs", "paired_outputs", "dataset", "dates"])
def test_fixture_contract_matches_saspy(
    name: str, inside: BridgedProcPythonEngine, live_engine: sashiny.SaspyEngine
) -> None:
    contract = sashiny.load(FIX / name / "contract.sashiny.yml")
    uploads = FIXTURE_UPLOADS.get(name)
    values = FIXTURE_VALUES.get(name, {})
    inner = inside.run(contract, values, today=TODAY, uploads=uploads)
    outer = live_engine.run(contract, values, today=TODAY, uploads=uploads)
    assert inner.status == "success", (inner.metadata, inner.log[-2000:])
    _assert_parity(inner, outer, name)


def test_log_comes_from_the_engines_own_capture(inside: BridgedProcPythonEngine) -> None:
    contract = sashiny.load(FIX / "minimal" / "contract.sashiny.yml")
    callback = inside._callback
    before = len(callback.parent_log)
    result = inside.run(contract, {}, today=TODAY)
    assert result.status == "success"
    assert "SASHINY-BEGIN" in result.log
    assert "SASHINY-END" in result.log
    # Everything between PRINTTO and its reset went to the capture file, not the job log.
    assert not any("SASHINY-BEGIN" in log for log in callback.parent_log[before:])


def test_work_is_reset_between_runs(inside: BridgedProcPythonEngine) -> None:
    by_id = {s.id: s for s in SCENARIOS}
    general, other = by_id["general"], by_id["general-msrp-40000"]
    first = inside.run(general.load(), general.values, today=TODAY)
    inside.run(other.load(), other.values, today=TODAY)
    again = inside.run(general.load(), general.values, today=TODAY)
    assert _tables(again) == _tables(first)


# --- failure cases ------------------------------------------------------------------


def _write_contract(folder: Path, program: str, **run: Any) -> sashiny.Contract:
    (folder / "program.sas").write_text(program, encoding="utf-8")
    data: dict[str, Any] = {
        "sashiny": 1,
        "program": "program.sas",
        "outputs": {"log": {"type": "log", "scope": "full"}},
    }
    if run:
        data["run"] = run
    path = folder / "contract.sashiny.yml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return sashiny.load(path)


def test_reset_work_in_a_shared_session_is_refused_before_sas(bridge_session: Any) -> None:
    shared = connect_bridged(bridge_session, own_session=False)
    contract = sashiny.load(FIX / "minimal" / "contract.sashiny.yml")
    result = shared.run(contract, {}, today=TODAY)
    assert result.status == "error"
    assert result.metadata["engine_error"] == RESET_REFUSED
    assert shared._callback.submits == 0


def test_shared_session_keeps_the_callers_work(bridge_session: Any, tmp_path: Path) -> None:
    bridge_session.submit("data work.callers_own; x = 42; run;")
    shared = connect_bridged(bridge_session, own_session=False)
    contract = _write_contract(tmp_path, "data work.mine; y = 1; run;\n", reset_work=False)
    result = shared.run(contract, {}, today=TODAY)
    assert result.status == "success", result.metadata.get("engine_error") or result.log[-2000:]
    assert bridge_session.exist("callers_own", "work")
    bridge_session.submit("proc datasets library=work nolist nowarn; delete callers_own; quit;")


def test_error_in_the_log_is_an_error(inside: BridgedProcPythonEngine, tmp_path: Path) -> None:
    contract = _write_contract(tmp_path, "data _null_; set work.does_not_exist; run;\n")
    result = inside.run(contract, {}, today=TODAY)
    assert result.status == "error"
    assert any(line["level"] == "error" for line in result.outputs["log"])
    # The session is still usable afterwards.
    ok = inside.run(sashiny.load(FIX / "minimal" / "contract.sashiny.yml"), {}, today=TODAY)
    assert ok.status == "success"


def test_program_with_its_own_printto_is_not_a_silent_success(
    inside: BridgedProcPythonEngine, tmp_path: Path
) -> None:
    """A program that resets PROC PRINTTO itself ends the engine's log capture early."""
    program = "proc printto log=log; run;\ndata _null_; set work.does_not_exist; run;\n"
    result = inside.run(_write_contract(tmp_path, program), {}, today=TODAY)
    assert result.status == "error", result.log[-2000:]
    ok = inside.run(sashiny.load(FIX / "minimal" / "contract.sashiny.yml"), {}, today=TODAY)
    assert ok.status == "success", ok.metadata.get("engine_error") or ok.log[-2000:]


def test_timeout_stops_the_engine_for_good(tmp_path: Path) -> None:
    """Runs last on a session of its own: the overrun keeps that session busy."""
    holder = _connect()
    session = holder._session()
    try:
        engine = connect_bridged(session, own_session=True)
        contract = _write_contract(
            tmp_path, "data _null_; rc = sleep(40, 1); run;\n", timeout_seconds=5
        )
        started = time.monotonic()
        result = engine.run(contract, {}, today=TODAY)
        assert time.monotonic() - started < 30
        assert result.status == "error"
        again = engine.run(sashiny.load(FIX / "minimal" / "contract.sashiny.yml"), {})
        assert again.status == "error"
        assert again.metadata["engine_error"] == DEAD_MESSAGE
        time.sleep(45)  # let the overrunning submit finish before ending the session
    finally:
        holder.close()
