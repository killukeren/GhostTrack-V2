"""Runtime configuration, driven by environment variables."""
from __future__ import annotations

import os
from pathlib import Path

def _timeout() -> float:
    try:
        value = float(os.environ.get("GHOSTTRACK_TIMEOUT", "8"))
    except ValueError:
        return 8.0
    return value if value > 0 else 8.0


DEFAULT_TIMEOUT = _timeout()
DEFAULT_REGION = os.environ.get("GHOSTTRACK_REGION", "ID").upper()
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 GhostTrack"
)


HISTORY_ENABLED = os.environ.get("GHOSTTRACK_NO_HISTORY", "").lower() not in ("1", "true", "yes")


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


def private_file(path: Path) -> Path:
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


def home_dir() -> Path:
    return Path(os.environ.get("GHOSTTRACK_HOME", Path.home() / ".ghosttrack"))


def output_dir() -> Path:
    private_dir(home_dir())
    return private_dir(home_dir() / "output")


def history_file() -> Path:
    return private_dir(home_dir()) / "history.jsonl"
