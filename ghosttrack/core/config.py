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


HISTORY_ENABLED = os.environ.get("GHOSTTRACK_NO_HISTORY", "").lower() not in ("1", "true", "yes")


def private_dir(path: Path) -> Path:
    """Create ``path`` readable only by the current user (0700)."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.chmod(0o700)
    except OSError:  # e.g. Windows or a directory we do not own
        pass
    return path


def private_file(path: Path) -> Path:
    """Restrict an existing file to the current user (0600)."""
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


def home_dir() -> Path:
    """Directory holding outputs and history (GHOSTTRACK_HOME or ~/.ghosttrack)."""
    return Path(os.environ.get("GHOSTTRACK_HOME", Path.home() / ".ghosttrack"))


def output_dir() -> Path:
    private_dir(home_dir())
    return private_dir(home_dir() / "output")


def history_file() -> Path:
    return private_dir(home_dir()) / "history.jsonl"
