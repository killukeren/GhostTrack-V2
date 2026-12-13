"""Dependency check with an actionable error message.

On Windows `python3` often points at a different installation than `python`.
Importing then fails with a raw traceback that explains nothing. This module
replaces that with instructions the user can actually follow.
"""

from __future__ import annotations

import sys

# (import name, pip name, required)
REQUIRED = (
    ("requests", "requests", True),
    ("rich", "rich", True),
    ("yaml", "PyYAML", True),
    ("phonenumbers", "phonenumbers", True),
    ("dns", "dnspython", False),
)


def missing() -> list[tuple[str, str]]:
    out = []
    for import_name, pip_name, required in REQUIRED:
        if not required:
            continue
        try:
            __import__(import_name)
        except ImportError:
            out.append((import_name, pip_name))
    return out


def explain(missing_deps: list[tuple[str, str]]) -> str:
    packages = " ".join(pip for _, pip in missing_deps)
    return "\n".join([
        "",
        "GhostTrack cannot start: dependencies are missing for this interpreter.",
        "",
        f"  interpreter : {sys.executable}",
        f"  version     : {sys.version.split()[0]}",
        "",
        "  missing     : " + ", ".join(name for name, _ in missing_deps),
        "",
        "Install with this exact command:",
        "",
        f'  "{sys.executable}" -m pip install {packages}',
        "",
        "Windows note: `python` and `python3` may point at two different",
        "installations. If you just installed a package into one of them, run",
        "GhostTrack with the same interpreter you installed into.",
        "",
    ])


def check_or_exit() -> None:
    missing_deps = missing()
    if missing_deps:
        sys.stderr.write(explain(missing_deps))
        raise SystemExit(1)
