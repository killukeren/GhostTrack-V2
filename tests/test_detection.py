"""Username detection rule engine.

The core fix in GhostTrack: `200 == found` is gone. These tests lock the new
behaviour so nobody can quietly bring it back.
"""

from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.username import _detect


def _resp(status=200, body="", url="https://example.test/user/x"):
    return Response(ok=True, status_code=status, url=url, text=body)


# -- status_code ---------------------------------------------------------

def test_status_code_found():
    site = {"check": {"type": "status_code", "found_codes": [200]}}
    status, _ = _detect(site, _resp(200))
    assert status == Status.FOUND


def test_status_code_not_found():
    site = {"check": {"type": "status_code", "found_codes": [200]}}
    status, _ = _detect(site, _resp(404))
    assert status == Status.NOT_FOUND


def test_status_code_does_not_treat_403_as_found():
    site = {"check": {"type": "status_code", "found_codes": [200]}}
    status, _ = _detect(site, _resp(403))
    assert status == Status.NOT_FOUND


# -- message -------------------------------------------------------------

def test_message_not_found_marker_wins():
    site = {"check": {"type": "message",
                      "not_found_msgs": ["Sorry, this page isn't available"]}}
    resp = _resp(200, "<html>Oops. Sorry, this page isn't available.</html>")
    status, _ = _detect(site, resp)
    assert status == Status.NOT_FOUND


def test_message_found_when_marker_absent():
    site = {"check": {"type": "message", "not_found_msgs": ["not available"]}}
    status, _ = _detect(site, _resp(200, "<html>profile page</html>"))
    assert status == Status.FOUND


def test_message_unknown_when_positive_marker_missing():
    site = {"check": {"type": "message",
                      "not_found_msgs": ["nope"],
                      "found_msgs": ["tgme_page_title"]}}
    status, _ = _detect(site, _resp(200, "<html>something else</html>"))
    assert status == Status.UNKNOWN


# -- response_url --------------------------------------------------------

def test_response_url_redirect_detected():
    site = {"check": {"type": "response_url", "not_found_urls": ["/login"]}}
    resp = _resp(200, "", url="https://example.test/login?next=/u/x")
    status, _ = _detect(site, resp)
    assert status == Status.NOT_FOUND


def test_response_url_found():
    site = {"check": {"type": "response_url", "not_found_urls": ["/login"]}}
    status, _ = _detect(site, _resp(200, "", url="https://example.test/u/x"))
    assert status == Status.FOUND


# -- api -----------------------------------------------------------------

def test_api_pointer_true():
    site = {"check": {"type": "api", "json_pointer": "user.exists",
                      "found_values": [True]}}
    status, _ = _detect(site, _resp(200, '{"user": {"exists": true}}'))
    assert status == Status.FOUND


def test_api_pointer_false():
    site = {"check": {"type": "api", "json_pointer": "user.exists",
                      "found_values": [True]}}
    status, _ = _detect(site, _resp(200, '{"user": {"exists": false}}'))
    assert status == Status.NOT_FOUND


# -- failure modes -------------------------------------------------------

def test_network_error_is_error_not_not_found():
    site = {"check": {"type": "status_code", "found_codes": [200]}}
    status, _ = _detect(site, Response(ok=False, error="Timeout"))
    assert status == Status.ERROR


def test_unknown_rule_type_is_unknown():
    site = {"check": {"type": "telepathy"}}
    status, _ = _detect(site, _resp(200))
    assert status == Status.UNKNOWN
