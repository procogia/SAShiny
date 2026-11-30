"""Build the Posit Connect showcase folder ``deploy/connect/python/`` from ``examples/``.

Git-backed Connect content deploys one committed folder holding the app, its files and a
``manifest.json``. ``examples/`` stays the single source of truth; this script copies what
the app needs into ``deploy/connect/python/``, adds ``app.py`` (from ``connect_app.py``) and
``requirements.txt``, and writes ``manifest.json`` with rsconnect-python.

Usage (from the repository root):

    python deploy/connect/build.py            # rebuild the folder and its manifest
    python deploy/connect/build.py --check    # verify the committed folder is up to date

Options:
    --sashiny VERSION   the released sashiny the app runs (default: SASHINY_VERSION below)
    --python VERSION    the Python version recorded in the manifest (default: PYTHON_VERSION)

``--check`` needs no network: it rebuilds into a temporary folder and compares every file
except ``manifest.json``, then checks that ``manifest.json`` lists exactly the committed
files with matching checksums. It exits with status 1 on any difference.
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
EXAMPLES = REPO / "examples"
OUT = HERE / "python"

SASHINY_VERSION = "0.4.1"  # released on PyPI; the showcase runs this, not main
PYTHON_VERSION = "3.12"  # must be a Python version available on the Connect server
RSCONNECT = "rsconnect-python==1.34.1"
EXTRAS = "shiny,saspy,upload,plotnine"

# Never copied: credential files (spec 6.7) and files the app does not use
# (data generators, command-line runners, R sources).
SECRET_NAMES = {".authinfo", "_authinfo", ".netrc", "_netrc", ".Renviron", ".env"}
SECRET_SUFFIXES = {".pem", ".key"}
SKIP_DIRS = {"__pycache__", ".git", ".venv", ".Rproj.user"}

NOTE = """\
# Generated: do not edit

This folder is the Posit Connect showcase (git-backed content). It is generated from
`examples/` and `deploy/connect/connect_app.py` by `deploy/connect/build.py`, which also
writes `requirements.txt` and `manifest.json`. Edit those sources and rebuild instead of
editing anything here. See `deploy/connect/README.md`.
"""


def _wanted(rel: Path) -> bool:
    """Whether an example file is copied into the showcase."""
    name = rel.name
    if any(part in SKIP_DIRS for part in rel.parts):
        return False
    if name in SECRET_NAMES or rel.suffix in SECRET_SUFFIXES:
        return False
    if rel.suffix == ".R":
        return False
    return not (rel.suffix == ".py" and not name.endswith("_charts.py"))


def build_files(dest: Path, sashiny_version: str, python_version: str) -> list[str]:
    """Write everything except ``manifest.json`` into ``dest``; return the examples copied."""
    examples = sorted(p.parent for p in EXAMPLES.glob("*/*.sashiny.yml"))
    names = sorted({d.name for d in examples})
    for d in sorted(set(examples)):
        for src in sorted(d.rglob("*")):
            rel = src.relative_to(EXAMPLES)
            if src.is_file() and _wanted(rel):
                target = dest / "examples" / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
    shutil.copyfile(HERE / "connect_app.py", dest / "app.py")
    (dest / "requirements.txt").write_text(
        f"sashiny[{EXTRAS}]=={sashiny_version}\n", encoding="utf-8"
    )
    (dest / "README.md").write_text(NOTE, encoding="utf-8")
    # rsconnect turns this into the manifest's Python version constraint, so Connect
    # does not have to guess from the publisher's environment.
    (dest / ".python-version").write_text(f"{python_version}\n", encoding="utf-8")
    return names


def write_manifest(dest: Path, python_version: str) -> None:
    """Write ``dest/manifest.json`` with rsconnect-python (needs uv and the network).

    rsconnect records the version of the interpreter it inspects, which would otherwise
    be whatever ``python`` is first on PATH. Pass it a ``python_version`` interpreter
    found (or installed) by uv, so the manifest matches the Connect server.
    """
    # Fixed commands with this script's own arguments; uv/uvx come from PATH by design.
    subprocess.run(["uv", "python", "install", python_version], check=True)  # noqa: S603, S607
    interpreter = subprocess.run(  # noqa: S603
        ["uv", "python", "find", python_version],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    cmd = [
        "uvx",
        "--python",
        python_version,
        "--from",
        RSCONNECT,
        "rsconnect",
        "write-manifest",
        "shiny",
        str(dest),
        "--entrypoint",
        "app:app",
        "--python",
        interpreter,
        "--overwrite",
    ]
    subprocess.run(cmd, check=True)  # noqa: S603 - fixed command, see above


def _files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def check(sashiny_version: str, python_version: str) -> list[str]:
    """Return every difference between the committed folder and a fresh build."""
    problems: list[str] = []
    if not OUT.is_dir():
        return [f"{OUT.relative_to(REPO)} does not exist: run build.py"]
    with tempfile.TemporaryDirectory(prefix="sashiny-connect-") as tmp:
        fresh = Path(tmp)
        build_files(fresh, sashiny_version, python_version)
        want, have = _files(fresh), _files(OUT) - {"manifest.json"}
        problems += [f"missing: {f}" for f in sorted(want - have)]
        problems += [f"not in examples/ any more: {f}" for f in sorted(have - want)]
        problems += [
            f"differs from source: {f}"
            for f in sorted(want & have)
            if not filecmp.cmp(fresh / f, OUT / f, shallow=False)
        ]
    manifest_path = OUT / "manifest.json"
    if not manifest_path.is_file():
        return [*problems, "manifest.json is missing: run build.py"]
    listed = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", {})
    committed = _files(OUT) - {"manifest.json"}
    problems += [f"manifest lists a missing file: {f}" for f in sorted(set(listed) - committed)]
    problems += [f"manifest does not list: {f}" for f in sorted(committed - set(listed))]
    for f in sorted(set(listed) & committed):
        digest = hashlib.md5((OUT / f).read_bytes()).hexdigest()  # noqa: S324 - rsconnect's checksum
        if listed[f].get("checksum") != digest:
            problems.append(f"manifest checksum is stale: {f}")
    return problems


def main() -> int:
    """Rebuild ``deploy/connect/python/``, or check it with ``--check``."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="verify instead of rebuilding")
    parser.add_argument("--sashiny", default=SASHINY_VERSION, help="released sashiny version")
    parser.add_argument("--python", default=PYTHON_VERSION, help="Python version on Connect")
    args = parser.parse_args()

    if args.check:
        problems = check(args.sashiny, args.python)
        if problems:
            print(f"{OUT.relative_to(REPO)} is out of date:", *problems, sep="\n  ")
            print("Rebuild with: python deploy/connect/build.py")
            return 1
        print(f"{OUT.relative_to(REPO)} is up to date.")
        return 0

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    names = build_files(OUT, args.sashiny, args.python)
    write_manifest(OUT, args.python)
    print(f"Built {OUT.relative_to(REPO)}: sashiny {args.sashiny}, Python {args.python}")
    print("Examples:", ", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
