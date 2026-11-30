"""SAShiny examples on Posit Connect (Python).

This is the source of ``deploy/connect/python/app.py``. Edit it here and rebuild with
``python deploy/connect/build.py``; never edit the copy in ``deploy/connect/python/``.

One tab per example contract under ``examples/`` (General, Pharma, AML, Forecasting,
Survival, and any example added later), all on one shared pool of live SAS sessions.
SAShiny runs programs only on a SAS system you are licensed to use; there is no
offline mode.

Configuration comes only from the Connect content's environment variables (Vars):

    SASHINY_LICENSE_ACK   true
    SASHINY_PROFILE       oda | viya | sas94
    SASHINY_ODA_REGION    us1 | us2 | eu1 | ap1 | ap2     (oda)
    SASHINY_VIYA_URL      https://viya.example.com          (viya)
    SASHINY_SAS94_HOST    sas94.example.com                 (sas94)
    SASHINY_SAS_USER      SAS user id                       (secret)
    SASHINY_SAS_PASSWORD  SAS password                      (secret)
"""

from __future__ import annotations

import importlib.util
import os
import warnings
from pathlib import Path
from typing import Any

import sashiny
from sashiny import modules
from shiny import App, Inputs, Outputs, Session, ui

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE / "examples"

# Tab labels and order for the known examples; any other example follows,
# labelled from its folder name.
LABELS = {
    "general": "General",
    "pharma": "Pharma",
    "aml": "AML",
    "forecasting": "Forecasting",
    "survival": "Survival",
}

# Chart render callbacks (spec 8.5) shipped with an example:
# example -> (file, {output id: function name}). A callback that cannot be
# loaded falls back to the contract's declarative chart.
CALLBACKS = {"survival": ("survival_charts.py", {"forest_plot": "forest_chart"})}

PROFILES = {
    "oda": "SAS OnDemand for Academics",
    "viya": "SAS Viya",
    "sas94": "SAS 9.4",
}


def _tracks() -> dict[str, tuple[str, Path]]:
    """Every example with a contract: tab id -> (label, contract path)."""
    found = {p.parent.name: p for p in sorted(EXAMPLES.glob("*/*.sashiny.yml"))}
    order = [k for k in LABELS if k in found] + sorted(k for k in found if k not in LABELS)
    return {k: (LABELS.get(k, k.replace("-", " ").title()), found[k]) for k in order}


def _chart_render(example: str) -> dict[str, Any] | None:
    """Load an example's chart callbacks, or ``None`` to use the declarative charts."""
    if example not in CALLBACKS:
        return None
    filename, outputs = CALLBACKS[example]
    path = EXAMPLES / example / filename
    try:
        spec = importlib.util.spec_from_file_location(f"{example}_charts", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return {oid: getattr(module, name) for oid, name in outputs.items()}
    except Exception as exc:  # any failure means "use the declarative chart"
        warnings.warn(
            f"{example} chart callbacks not loaded ({exc}); using the declarative charts",
            stacklevel=1,
        )
        return None


TRACKS = _tracks()
CONTRACTS = {tid: sashiny.load(path) for tid, (_label, path) in TRACKS.items()}
CHART_RENDER = {tid: _chart_render(tid) for tid in TRACKS}

PROFILE = os.environ.get("SASHINY_PROFILE", "")
if PROFILE in PROFILES:
    STATUS = f"Connected to **{PROFILES[PROFILE]}**."
else:
    STATUS = (
        "**Not configured:** set `SASHINY_PROFILE` (`oda`, `viya` or `sas94`) and the "
        "other `SASHINY_*` variables on this Connect content, then restart it."
    )

# One shared pool for every browser session, so `max_size` bounds the live SAS
# sessions this process opens (issue #62). Sessions start on the first run.
ENGINE = sashiny.Pool(sashiny.connect_from_env, max_size=2)

app_ui = ui.page_navbar(
    ui.nav_panel(
        "About",
        ui.markdown(
            "SAShiny turns unchanged SAS programs into Shiny apps. Each tab is one SAS "
            "program plus a sidecar YAML contract: the program runs exactly as written, "
            "and the contract declares its inputs and outputs. Set the inputs and press Run.\n\n"
            "Every result comes from a live SAS session. Source: "
            "[github.com/procogia/SAShiny](https://github.com/procogia/SAShiny)."
        ),
    ),
    *[
        ui.nav_panel(label, modules.program_ui(tid, CONTRACTS[tid]))
        for tid, (label, _path) in TRACKS.items()
    ],
    title="SAShiny examples",
    sidebar=ui.sidebar(
        ui.markdown(
            f"{STATUS} SAShiny does not provide SAS: the publisher is responsible for "
            "access to the SAS system and for its licence."
        ),
        open="closed",
    ),
)


def server(input: Inputs, output: Outputs, session: Session) -> None:
    """Serve every example on the shared pool."""
    for tid in TRACKS:
        modules.program_server(tid, CONTRACTS[tid], ENGINE, chart_render=CHART_RENDER[tid])


app = App(app_ui, server)
