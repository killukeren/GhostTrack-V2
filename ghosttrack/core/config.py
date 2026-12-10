"""Runtime configuration, driven by environment variables."""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_TIMEOUT = float(os.environ.get("GHOSTTRACK_TIMEOUT", "8"))
DEFAULT_REGION = os.environ.get("GHOSTTRACK_REGION", "ID").upper()
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 GhostTrack"
)


def home_dir() -> Path:
    """Directory holding outputs and history (GHOSTTRACK_HOME or ~/.ghosttrack)."""
    return Path(os.environ.get("GHOSTTRACK_HOME", Path.home() / ".ghosttrack"))


def output_dir() -> Path:
    path = home_dir() / "output"
    path.mkdir(parents=True, exist_ok=True)
    return path


def history_file() -> Path:
    home = home_dir()
    home.mkdir(parents=True, exist_ok=True)
    return home / "history.jsonl"
