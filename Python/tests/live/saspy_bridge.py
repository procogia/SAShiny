"""Run the PROC PYTHON engine against a remote SAS session (test only, #128).

We have no SAS system with PROC PYTHON, but every SAS statement the in-session
engine generates (``PROC PRINTTO`` log capture, ``ODS HTML5`` listing, the §6.2
reset, the wrapper, the downloads) runs the same in any SAS session. This bridge
lets the unchanged :class:`~sashiny.engines.procpython.ProcPythonEngine` drive a
saspy session (ODA in practice) instead:

* :class:`SaspyCallback` stands in for the ``SAS`` object PROC PYTHON injects.
  Like the real one, ``submit`` returns nothing, so the engine has to capture
  the log itself. It has no ``workpath`` method, so the engine falls back to
  ``%sysfunc(pathname(work))`` through ``symget``.
* :class:`RemoteWork` replaces the engine's local-disk access to WORK files
  (PROC PYTHON runs on the SAS server; this test machine does not) with saspy
  downloads. The paths in the SAS code and the log are the real remote ones.

What this cannot check: the real callback's method signatures and return
values, reading WORK from the local disk, PROC PYTHON lockdown settings, and
``endsas`` (in PROC PYTHON it ends the parent job; here it would end the saspy
session). Those need a SAS system with PROC PYTHON (``probe.sas``).
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from sashiny.engines.procpython import ProcPythonEngine, _InSessionSAS

__all__ = ["BridgedProcPythonEngine", "RemoteWork", "SaspyCallback", "connect_bridged"]

_DATASET = re.compile(r"^(\w+)\.(\w+)(?:\((.*)\))?$", re.DOTALL)
_OPTION = re.compile(r"^\s*(obs)=(\d+)(?:\s+(keep)=(.+?))?\s*$|^\s*(keep)=(.+?)\s*$", re.DOTALL)


class SaspyCallback:
    """The PROC PYTHON ``SAS`` object, implemented on a saspy ``SASsession``.

    Args:
        session: A connected saspy ``SASsession``.

    Attributes:
        parent_log: What each ``submit`` wrote to the session log. In PROC PYTHON
            this would land in the parent job's log; the engine never sees it.
        submits: Number of ``submit`` calls.

    """

    def __init__(self, session: Any) -> None:
        self.session = session
        self.parent_log: list[str] = []
        self.submits = 0

    def submit(self, code: str) -> None:
        """Run a complete SAS program; return nothing (the log is not returned)."""
        self.submits += 1
        res = self.session.submit(code, results="TEXT")
        self.parent_log.append(str(res.get("LOG", "")))

    def symget(self, name: str) -> str:
        """Return a macro variable's value as text."""
        return str(self.session.symget(name))

    def symput(self, name: str, value: Any) -> None:
        """Set a global macro variable."""
        self.session.symput(name, value)

    def sd2df(self, dataset: str) -> Any:
        """Read ``lib.mem`` or ``lib.mem(obs=n keep=...)`` into a DataFrame."""
        m = _DATASET.match(dataset.strip())
        if not m:
            raise ValueError(f"not a data set name: {dataset!r}")
        libref, table, options = m.groups()
        dsopts: dict[str, Any] = {}
        if options:
            o = _OPTION.match(options)
            if not o:
                raise ValueError(f"data set options the bridge does not map: {options!r}")
            if o.group(1):
                dsopts["obs"] = int(o.group(2))
            keep = o.group(4) or o.group(6)
            if keep:
                dsopts["keep"] = keep.strip()
        if not self.session.exist(table, libref):
            raise LookupError(f"{dataset} does not exist")
        return self.session.sd2df(table, libref, dsopts=dsopts or None)

    def df2sd(self, df: Any, dataset: str) -> None:
        """Write a DataFrame to ``lib.mem``."""
        libref, table = dataset.split(".", 1)
        self.session.df2sd(df, table=table, libref=libref)


class RemoteWork(_InSessionSAS):
    """Reach WORK files on the remote SAS server through saspy."""

    sas: SaspyCallback

    def _read(self, path: Path) -> str:
        with tempfile.TemporaryDirectory(prefix="sashiny-bridge-") as tmp:
            local = Path(tmp) / path.name
            if not self._fetch(local, path):
                return ""
            return local.read_text(encoding="utf-8", errors="replace")

    def _remove(self, path: Path) -> None:
        # The engine built the path from WORK and checked it (_SAFE_PATH).
        self.sas.session.submit(
            f'data _null_; rc = filename("_sxdel", "{path}"); '
            'if rc = 0 and fexist("_sxdel") then rc = fdelete("_sxdel"); '
            'rc = filename("_sxdel"); run;'
        )

    def download(self, localfile: str, remotefile: str, overwrite: bool = True) -> dict[str, Any]:
        if self._fetch(Path(localfile), Path(remotefile)):
            return {"Success": True, "LOG": ""}
        return {"Success": False, "LOG": f"{remotefile} not found"}

    def _fetch(self, local: Path, remote: Path) -> bool:
        try:
            res = self.sas.session.download(str(local), str(remote), overwrite=True)
        except Exception:  # saspy raises for some missing-file cases
            return False
        return bool(isinstance(res, dict) and res.get("Success")) and local.is_file()


class BridgedProcPythonEngine(ProcPythonEngine):
    """The unchanged PROC PYTHON engine, with WORK files reached through saspy."""

    adapter = RemoteWork


def connect_bridged(session: Any, *, own_session: bool = True) -> BridgedProcPythonEngine:
    """Return the in-session engine driving ``session`` as if it were PROC PYTHON.

    Using it acknowledges the SAS licence for that system, as every live test does.
    """
    return BridgedProcPythonEngine(
        SaspyCallback(session), license_ack=True, own_session=own_session
    )
