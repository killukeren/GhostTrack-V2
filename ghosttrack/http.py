"""HTTP layer.

One place for every outgoing request:
- a timeout is mandatory (default from config)
- retries with exponential backoff on 429/5xx/network errors
- User-Agent rotated per request
- optional response cache
- optional Netscape cookie file for sites that only answer when signed in

Failures are always returned as a value; raw exceptions never reach callers.
"""

from __future__ import annotations

import itertools
import random
import threading
import time
from dataclasses import dataclass
from http.cookiejar import LoadError, MozillaCookieJar
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

from . import config
from .cache import Cache


@dataclass
class Response:
    """HTTP result wrapper. `ok=False` means the request never completed."""

    ok: bool
    status_code: int | None = None
    url: str = ""
    text: str = ""
    headers: dict[str, str] | None = None
    elapsed_ms: int = 0
    error: str = ""
    from_cache: bool = False
    attempts: int = 0
    truncated: bool = False
    content: bytes | None = None

    @property
    def lower(self) -> str:
        return (self.text or "").lower()

    def json(self) -> Any:
        import json as _json

        return _json.loads(self.text or "null")


_UA_CYCLE = itertools.cycle(config.USER_AGENTS)
_UA_LOCK = threading.Lock()


def _next_ua() -> str:
    with _UA_LOCK:
        return next(_UA_CYCLE)


class HttpClient:
    def __init__(
        self,
        cache: Cache | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        proxy: str | None = None,
        verify_tls: bool = True,
        cookies_path: str | None = None,
    ) -> None:
        self.timeout = config.TIMEOUT if timeout is None else timeout
        self.retries = config.RETRIES if retries is None else retries
        self.cache = cache
        self.verify_tls = verify_tls
        self.proxy = proxy or config.PROXY
        self.cookies_path = cookies_path or config.COOKIES_PATH
        self._local = threading.local()
        self._cookies: list = []
        self._cookie_domains: set[str] = set()
        if self.cookies_path:
            self._read_cookies()

    # -- session --------------------------------------------------------
    def _read_cookies(self) -> None:
        """Load the Netscape cookie file once, at construction time.

        Loading here (not on first request) lets `has_session_for()` answer
        without touching the network.
        """
        path = Path(self.cookies_path)
        if not path.exists():
            return
        try:
            jar = MozillaCookieJar(str(path))
            jar.load(ignore_discard=True, ignore_expires=True)
        except (OSError, LoadError):
            return
        for cookie in jar:
            self._cookies.append(cookie)
            domain = (cookie.domain or "").lstrip(".").lower()
            if domain:
                self._cookie_domains.add(domain)

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            adapter = HTTPAdapter(pool_connections=32, pool_maxsize=64, max_retries=0)
            session.mount("https://", adapter)
            session.mount("http://", adapter)
            if self.proxy:
                session.proxies = {"http": self.proxy, "https": self.proxy}
            for cookie in self._cookies:
                try:
                    session.cookies.set_cookie(cookie)
                except (ValueError, TypeError):
                    continue
            self._local.session = session
        return session

    def has_session_for(self, url: str) -> bool:
        """True when a loaded cookie matches this host."""
        if not self._cookie_domains:
            return False
        host = (urlparse(url).hostname or "").lower()
        return any(
            host == domain or host.endswith("." + domain)
            for domain in self._cookie_domains
            if domain
        )

    def cookie_value(self, name: str) -> str | None:
        """Return a cookie value by name, regardless of domain.

        Some Google endpoints require the raw SAPISID value in a signed
        Authorization header, not an automatic domain cookie.
        """
        for cookie in self._cookies:
            if cookie.name == name and cookie.value:
                return cookie.value
        return None

    def google_cookies(self) -> dict[str, str]:
        """Cookies usable against google.com hosts, as a plain dict."""
        out = {}
        for cookie in self._cookies:
            domain = (cookie.domain or "").lstrip(".").lower()
            if domain.endswith("google.com") and cookie.value:
                out[cookie.name] = cookie.value
        return out

    def close(self) -> None:
        session = getattr(self._local, "session", None)
        if session is not None:
            session.close()
            self._local.session = None

    # -- request --------------------------------------------------------
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        data: Any = None,
        json_body: Any = None,
        cookies: dict[str, str] | None = None,
        allow_redirects: bool = True,
        use_cache: bool = True,
        raw: bool = False,
        cache_key_extra: Any = None,
    ) -> Response:
        method = method.upper()
        if raw:
            use_cache = False

        key = None
        if self.cache is not None and use_cache:
            key = Cache.make_key(method, url, {
                "p": params, "d": data, "j": json_body,
                "r": allow_redirects, "x": cache_key_extra,
            })
            cached = self.cache.get(key)
            if cached is not None:
                return Response(
                    ok=cached.get("ok", True),
                    status_code=cached.get("status_code"),
                    url=cached.get("url", url),
                    text=cached.get("text", ""),
                    headers=cached.get("headers") or {},
                    elapsed_ms=cached.get("elapsed_ms", 0),
                    error=cached.get("error", ""),
                    from_cache=True,
                    attempts=cached.get("attempts", 1),
                    truncated=cached.get("truncated", False),
                )

        base_headers = {
            "User-Agent": _next_ua(),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Connection": "close",
        }
        if headers:
            base_headers.update(headers)

        started = time.perf_counter()
        last_error = ""
        attempts = 0
        response: requests.Response | None = None

        for attempt in range(self.retries + 1):
            attempts = attempt + 1
            try:
                response = self._session().request(
                    method,
                    url,
                    headers=base_headers,
                    params=params,
                    data=data,
                    json=json_body,
                    cookies=cookies,
                    timeout=self.timeout,
                    allow_redirects=allow_redirects,
                    verify=self.verify_tls,
                )
            except requests.exceptions.SSLError as exc:
                # Retry once without verification: some sites ship broken chains.
                if not self.verify_tls:
                    last_error = f"SSLError: {exc}"
                    self._sleep(attempt)
                    continue
                last_error = f"SSLError: {exc}"
                try:
                    import urllib3

                    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                    response = self._session().request(
                        method, url, headers=base_headers, params=params,
                        data=data, json=json_body, cookies=cookies,
                        timeout=self.timeout,
                        allow_redirects=allow_redirects, verify=False,
                    )
                except requests.RequestException as exc2:
                    last_error = f"{type(exc2).__name__}: {exc2}"
                    self._sleep(attempt)
                    continue
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                self._sleep(attempt)
                continue

            if response.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                last_error = f"HTTP {response.status_code}"
                self._sleep(attempt, retry_after=response.headers.get("Retry-After"))
                continue
            break

        elapsed_ms = int((time.perf_counter() - started) * 1000)

        if response is None:
            failed = Response(ok=False, url=url, error=last_error,
                              elapsed_ms=elapsed_ms, attempts=attempts)
            if key:
                self.cache.set(key, {  # type: ignore[union-attr]
                    "ok": False, "status_code": None, "url": url, "text": "",
                    "headers": {}, "elapsed_ms": elapsed_ms,
                    "error": last_error, "attempts": attempts, "truncated": False,
                })
            return failed

        if raw:
            # Binary path: never decode, never cache.
            return Response(
                ok=True,
                status_code=response.status_code,
                url=str(response.url),
                headers=dict(response.headers),
                elapsed_ms=elapsed_ms,
                attempts=attempts,
                content=response.content,
            )

        body = response.text or ""
        truncated = len(body) > config.MAX_BODY_BYTES
        if truncated:
            body = body[: config.MAX_BODY_BYTES]

        result = Response(
            ok=True,
            status_code=response.status_code,
            url=str(response.url),
            text=body,
            headers=dict(response.headers),
            elapsed_ms=elapsed_ms,
            attempts=attempts,
            truncated=truncated,
        )
        if key:
            self.cache.set(key, {  # type: ignore[union-attr]
                "ok": True, "status_code": result.status_code, "url": result.url,
                "text": result.text, "headers": result.headers,
                "elapsed_ms": elapsed_ms, "error": "", "attempts": attempts,
                "truncated": truncated,
            })
        return result

    def get(self, url: str, **kwargs: Any) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> Response:
        return self.request("POST", url, **kwargs)

    def head(self, url: str, **kwargs: Any) -> Response:
        kwargs.setdefault("use_cache", False)
        return self.request("HEAD", url, **kwargs)

    # -- util -----------------------------------------------------------
    def _sleep(self, attempt: int, retry_after: str | None = None) -> None:
        delay = config.BACKOFF_BASE * (2 ** attempt)
        if retry_after:
            try:
                delay = max(delay, min(float(retry_after), 10.0))
            except (TypeError, ValueError):
                pass
        time.sleep(delay + random.uniform(0, 0.35))
