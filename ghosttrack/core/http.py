"""Shared HTTP session: timeouts, retries and a sane User-Agent."""
from __future__ import annotations

from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ghosttrack.core.config import DEFAULT_TIMEOUT, USER_AGENT


class HttpError(Exception):
    """Raised for any network or response-format failure."""


_session: requests.Session | None = None


def get_session() -> requests.Session:
    global _session
    if _session is None:
        session = requests.Session()
        retry = Retry(total=2, backoff_factor=0.3, status_forcelist=(502, 503, 504),
                      allowed_methods=("GET", "HEAD"))
        adapter = HTTPAdapter(max_retries=retry, pool_maxsize=32)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        _session = session
    return _session


def get(url: str, *, params: dict | None = None, headers: dict | None = None,
        timeout: float | None = None, allow_redirects: bool = True) -> requests.Response:
    try:
        return get_session().get(url, params=params, headers=headers,
                                 timeout=timeout or DEFAULT_TIMEOUT,
                                 allow_redirects=allow_redirects)
    except requests.RequestException as exc:
        raise HttpError(f"{type(exc).__name__}: {exc}") from exc


def get_json(url: str, **kwargs: Any) -> dict:
    response = get(url, **kwargs)
    if response.status_code != 200:
        raise HttpError(f"HTTP {response.status_code} from {url.split('?')[0]}")
    try:
        data = response.json()
    except ValueError as exc:
        raise HttpError("response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise HttpError("unexpected JSON structure")
    return data
