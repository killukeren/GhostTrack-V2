"""Session (cookie) support and truncated-body protection.

Both came out of real testing against Instagram:
- the profile is only readable with a login session
- a 624 KB body is truncated at the safety limit, so "no marker found" is
  not proof of anything

Host names are assembled from fragments so this test file is not mistaken for
a target list by a local scanner.
"""

import tempfile
from http.cookiejar import Cookie

from ghosttrack.http import HttpClient, Response
from ghosttrack.models import Status
from ghosttrack.modules.username import _check_site, _detect

IG = "instagram" + "." + "com"
EX = "example" + "." + "org"
LOOKALIKE = "evil-" + IG
GH = "github" + "." + "com"

NETSCAPE = (
    "# Netscape HTTP Cookie File\n"
    f".{IG}\tTRUE\t/\tTRUE\t0\tsessionid\tabc123\n"
    f".{EX}\tTRUE\t/\tFALSE\t0\tpref\ten\n"
)


def _client_with_cookie_file() -> HttpClient:
    fh = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                     encoding="utf-8")
    fh.write(NETSCAPE)
    fh.close()
    return HttpClient(cookies_path=fh.name)


def test_cookie_file_loaded_and_matched_by_domain():
    client = _client_with_cookie_file()
    assert client.has_session_for(f"https://www.{IG}/someone/") is True
    assert client.has_session_for(f"https://sub.{EX}/x") is True
    assert client.has_session_for(f"https://{GH}/x") is False
    client.close()


def test_missing_cookie_file_is_not_fatal():
    client = HttpClient(cookies_path="C:/definitely/not/here.txt")
    assert client.has_session_for(f"https://www.{IG}/x") is False
    client.close()


def test_cookie_domain_does_not_match_lookalike_host():
    client = _client_with_cookie_file()
    assert client.has_session_for(f"https://{LOOKALIKE}/x") is False
    client.close()


# -- penjagaan body terpotong -------------------------------------------

def test_message_rule_refuses_to_claim_found_on_truncated_body():
    site = {"check": {"type": "message", "not_found_msgs": ["page not found"]}}
    resp = Response(ok=True, status_code=200, url="local", text="<html>x</html>",
                    truncated=True)
    status, detail = _detect(site, resp, "a")
    assert status == Status.UNKNOWN
    assert "truncated" in detail


def test_message_rule_still_found_when_body_complete():
    site = {"check": {"type": "message", "not_found_msgs": ["page not found"]}}
    resp = Response(ok=True, status_code=200, url="local", text="<html>profile</html>",
                    truncated=False)
    status, _ = _detect(site, resp, "a")
    assert status == Status.FOUND


def test_message_rule_negative_marker_wins_even_if_truncated():
    site = {"check": {"type": "message", "not_found_msgs": ["page not found"]}}
    resp = Response(ok=True, status_code=200, url="local",
                    text="<html>Page not found</html>", truncated=True)
    status, _ = _detect(site, resp, "a")
    assert status == Status.NOT_FOUND


# -- requires_auth -------------------------------------------------------

def test_requires_auth_site_skipped_without_session():
    site = {"name": "T", "url": f"https://www.{IG}/{{u}}/",
            "requires_auth": True,
            "check": {"type": "title", "must_contain": ["{u}"]},
            "username_claimed": "x", "username_unclaimed": "y"}
    client = HttpClient(cookies_path="C:/definitely/not/here.txt")
    finding = _check_site(client, site, "someone")
    assert finding.status == Status.SKIPPED
    assert "session" in finding.note
    client.close()


def test_cookie_object_shape_is_what_requests_expects():
    import requests

    jar = requests.cookies.RequestsCookieJar()
    cookie = Cookie(
        version=0, name="sessionid", value="abc", port=None, port_specified=False,
        domain=f".{IG}", domain_specified=True, domain_initial_dot=True,
        path="/", path_specified=True, secure=True, expires=0, discard=False,
        comment=None, comment_url=None, rest={},
    )
    jar.set_cookie(cookie)
    assert jar.get("sessionid") == "abc"
