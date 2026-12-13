"""Runtime configuration.

Every value can be overridden through an environment variable so the code
never has to be edited while tuning in the field.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# --- HTTP ---------------------------------------------------------------
TIMEOUT = _env_float("GHOSTTRACK_TIMEOUT", 12.0)
RETRIES = _env_int("GHOSTTRACK_RETRIES", 2)
BACKOFF_BASE = _env_float("GHOSTTRACK_BACKOFF", 0.7)
CONCURRENCY = _env_int("GHOSTTRACK_CONCURRENCY", 24)
PROXY = os.environ.get("GHOSTTRACK_PROXY") or None
COOKIES_PATH = os.environ.get("GHOSTTRACK_COOKIES") or None

# Google Geolocation API key for the BSSID module (billing must be enabled).
GOOGLE_KEY = os.environ.get("GHOSTTRACK_GOOGLE_KEY") or None

# Optional key file for the Google-backed modules. See data/keys.example.yaml.
KEYS_FILE = Path(
    os.environ.get("GHOSTTRACK_KEYS") or PROJECT_DIR / "data" / "keys.yaml"
)

_keys_cache: dict | None = None


def load_keys() -> dict:
    """Read data/keys.yaml once. Missing or broken files are simply empty."""
    global _keys_cache
    if _keys_cache is not None:
        return _keys_cache
    _keys_cache = {}
    if not KEYS_FILE.exists():
        return _keys_cache
    try:
        import yaml

        data = yaml.safe_load(KEYS_FILE.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return _keys_cache
    _keys_cache = data if isinstance(data, dict) else {}
    return _keys_cache


def key_for(service: str) -> tuple[str | None, str | None]:
    """Return (key, origin) for a Google service name, or (None, None)."""
    entry = (load_keys().get("google") or {}).get(service) or {}
    key = entry.get("key") or None
    origin = entry.get("origin") or None
    return key, origin


def secret(section: str, name: str) -> str | None:
    """Return a plain value from data/keys.yaml: section -> name -> value."""
    return ((load_keys().get(section) or {}).get(name) or None)

# Largest body kept for marker matching.
MAX_BODY_BYTES = _env_int("GHOSTTRACK_MAX_BODY", 512 * 1024)

# --- Cache --------------------------------------------------------------
CACHE_ENABLED = os.environ.get("GHOSTTRACK_NO_CACHE", "") == ""
CACHE_TTL = _env_int("GHOSTTRACK_CACHE_TTL", 60 * 60 * 6)  # 6 hours
CACHE_PATH = Path(
    os.environ.get("GHOSTTRACK_CACHE_PATH")
    or Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache"))
    / "ghosttrack" / "cache.db"
)

# --- Data ---------------------------------------------------------------
SITES_FILE = Path(
    os.environ.get("GHOSTTRACK_SITES") or PROJECT_DIR / "data" / "sites.yaml"
)

# Honest label: geo-IP is an estimate, never a street address.
GEO_DISCLAIMER = (
    "Geo-IP is estimated from ISP and datacenter registries, "
    "not the device location or a home address."
)

USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.6 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:129.0) Gecko/20100101 Firefox/129.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
)
