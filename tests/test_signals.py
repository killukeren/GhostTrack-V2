"""Tests for the new signals: title, api (POST/list), and combine.

This is the second stage of the fix: sites that render profiles with
JavaScript still deliver `<title>` from the server, so the title can be
evidence.
"""

from ghosttrack.html import title
from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.username import _detect, _pointer, _subst, _truthy


def _resp(body="", status=200, url="https://example.test/u/x"):
    return Response(ok=True, status_code=status, url=url, text=body)


# -- html.title ----------------------------------------------------------

def test_title_prefers_og_title():
    html = ('<html><head><title>fallback</title>'
            '<meta property="og:title" content="alice (@alice)"></head></html>')
    assert title(html) == "alice (@alice)"


def test_title_falls_back_to_title_tag():
    assert title("<html><head><title>Alice - Site</title></head></html>") == "Alice - Site"


def test_title_unescapes_entities_and_collapses_space():
    assert title("<title>A &amp; B\n   C</title>") == "A & B C"


def test_title_empty_when_missing():
    assert title("<html><body>no head</body></html>") == ""
    assert title("") == ""


# -- rule: title ---------------------------------------------------------

def test_title_found_when_username_in_title():
    site = {"check": {"type": "title", "must_contain": ["{u}"]}}
    resp = _resp("<title>alice (@alice) • Photos</title>")
    status, _ = _detect(site, resp, "alice")
    assert status == Status.FOUND


def test_title_not_found_when_generic_marker():
    site = {"check": {"type": "title", "must_contain": ["{u}"],
                      "not_found_msgs": ["page not found"]}}
    resp = _resp("<title>Page not found • Site</title>")
    status, _ = _detect(site, resp, "zzq9xnoex9481")
    assert status == Status.NOT_FOUND


def test_title_unknown_when_username_absent_but_no_error_marker():
    """Never claim found, and never claim absence without evidence either."""
    site = {"check": {"type": "title", "must_contain": ["{u}"]}}
    resp = _resp("<title>Welcome to the site</title>")
    status, _ = _detect(site, resp, "alice")
    assert status == Status.UNKNOWN


def test_title_unknown_when_no_title_at_all():
    site = {"check": {"type": "title", "must_contain": ["{u}"]}}
    status, _ = _detect(site, _resp("<html><body>x</body></html>"), "alice")
    assert status == Status.UNKNOWN


# -- rule: api -----------------------------------------------------------

def test_api_truthy_pointer_found():
    site = {"check": {"type": "api", "json_pointer": "data.user.id"}}
    resp = _resp('{"data": {"user": {"id": 42}}}')
    status, _ = _detect(site, resp, "alice")
    assert status == Status.FOUND


def test_api_missing_pointer_not_found():
    site = {"check": {"type": "api", "json_pointer": "data.user.id",
                      "absent_means_not_found": True}}
    resp = _resp('{"data": {}}')
    status, _ = _detect(site, resp, "alice")
    assert status == Status.NOT_FOUND


def test_api_empty_list_is_not_found():
    site = {"check": {"type": "api", "json_pointer": "users"}}
    resp = _resp('{"users": []}')
    status, _ = _detect(site, resp, "zzq9xnoex9481")
    assert status == Status.NOT_FOUND


def test_api_nonempty_list_is_found():
    site = {"check": {"type": "api", "json_pointer": "users"}}
    resp = _resp('{"users": [{"name": "alice"}]}')
    status, _ = _detect(site, resp, "alice")
    assert status == Status.FOUND


def test_api_pointer_accepts_index():
    data = {"items": [{"ok": True}]}
    assert _pointer(data, "items.0.ok") is True


def test_api_not_json_is_unknown():
    site = {"check": {"type": "api", "json_pointer": "x"}}
    status, _ = _detect(site, _resp("<html>nope</html>"), "alice")
    assert status == Status.UNKNOWN


# -- rule: combine -------------------------------------------------------

def test_combine_all_found():
    site = {"check": {"type": "combine", "signals": [
        {"type": "status_code", "found_codes": [200]},
        {"type": "title", "must_contain": ["{u}"]},
    ]}}
    resp = _resp("<title>alice profile</title>")
    status, detail = _detect(site, resp, "alice")
    assert status == Status.FOUND
    assert "status_code=found" in detail


def test_combine_disagreement_is_unknown():
    site = {"check": {"type": "combine", "signals": [
        {"type": "status_code", "found_codes": [200]},
        {"type": "title", "must_contain": ["{u}"]},
    ]}}
    resp = _resp("<title>generic page</title>")
    status, detail = _detect(site, resp, "alice")
    assert status == Status.UNKNOWN
    assert "signals disagree" in detail


def test_combine_all_not_found():
    site = {"check": {"type": "combine", "signals": [
        {"type": "status_code", "found_codes": [200]},
        {"type": "title", "must_contain": ["{u}"], "not_found_msgs": ["not found"]},
    ]}}
    resp = _resp("<title>User not found</title>", status=404)
    status, _ = _detect(site, resp, "zzq9xnoex9481")
    assert status == Status.NOT_FOUND


# -- helpers -------------------------------------------------------------

def test_subst_handles_both_placeholders():
    assert _subst("https://x/{u}/{}/", "bob") == "https://x/bob/bob/"


def test_truthy_rules():
    assert _truthy(None) is False
    assert _truthy(False) is False
    assert _truthy("") is False
    assert _truthy([]) is False
    assert _truthy({}) is False
    assert _truthy(0) is True
    assert _truthy("x") is True
