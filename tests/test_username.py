import pytest

from ghosttrack.core import http
from ghosttrack.modules import username as u


class Resp:
    def __init__(self, code): self.status_code = code


def test_validate():
    assert u.validate("@alice") == "alice"
    for bad in ("", "a b", "../x", "x" * 51, "a/b"):
        with pytest.raises(ValueError):
            u.validate(bad)


def test_statuses(monkeypatch):
    codes = {"https://ok/a": 200, "https://gone/a": 404, "https://blocked/a": 999}
    monkeypatch.setattr(http, "get", lambda url, **kw: Resp(codes[url]))
    sites = [
        {"name": "ok", "url": "https://ok/{}", "reliable": True},
        {"name": "soft", "url": "https://ok/{}", "reliable": False},
        {"name": "gone", "url": "https://gone/{}", "reliable": True},
        {"name": "blocked", "url": "https://blocked/{}", "reliable": True},
    ]
    got = {r.name: r.status for r in u.check_username("a", sites)}
    assert got == {"ok": u.FOUND, "soft": u.POSSIBLE, "gone": u.NOT_FOUND, "blocked": u.UNKNOWN}


def test_network_error_is_unknown(monkeypatch):
    def boom(url, **kw): raise http.HttpError("x")
    monkeypatch.setattr(http, "get", boom)
    assert u.check_site({"name": "n", "url": "https://x/{}", "reliable": True}, "a").status == u.UNKNOWN


def test_sites_have_no_duplicates():
    names = [s["name"] for s in u.SITES]
    assert len(names) == len(set(names))


def test_workers_are_clamped():
    assert u._workers("0") == 1
    assert u._workers("-4") == 1
    assert u._workers("5000") == 50
