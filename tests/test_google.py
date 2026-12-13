"""Google account lookup tests (GHunt email/gaia technique).

No live calls: the signing function is checked against its own definition and
the HTTP path uses a stub client.
"""

import hashlib
import tempfile

from ghosttrack.http import HttpClient, Response
from ghosttrack.models import Status
from ghosttrack.modules.google import HOST, sapisidhash

NETSCAPE = (
    "# Netscape HTTP Cookie File\n"
    ".google.com\tTRUE\t/\tTRUE\t0\tSAPISID\tsecret-value\n"
    ".google.com\tTRUE\t/\tTRUE\t0\tSID\tother-value\n"
)

EMAIL = "someone@gmail.com"


class _Stub:
    def __init__(self, response: Response):
        self.response = response
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def _client_with_cookies() -> HttpClient:
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                        encoding="utf-8")
    handle.write(NETSCAPE)
    handle.close()
    return HttpClient(cookies_path=handle.name)


def _ok(body: str, status: int = 200) -> Response:
    return Response(ok=True, status_code=status, url="local", text=body)


# -- signing -------------------------------------------------------------

def test_sapisidhash_matches_the_documented_formula():
    stamp = 1_700_000_000
    origin = "https://photos.google.com"
    expected = hashlib.sha1(
        f"{stamp} secret-value {origin}".encode()).hexdigest()
    assert sapisidhash("secret-value", origin, stamp) == f"{stamp}_{expected}"


def test_sapisidhash_changes_with_timestamp():
    origin = "https://photos.google.com"
    assert sapisidhash("s", origin, 1) != sapisidhash("s", origin, 2)


def test_sapisidhash_changes_with_origin():
    assert sapisidhash("s", "https://a.example", 1) != sapisidhash(
        "s", "https://b.example", 1)


# -- cookies -------------------------------------------------------------

def test_cookie_value_reads_by_name():
    client = _client_with_cookies()
    assert client.cookie_value("SAPISID") == "secret-value"
    assert client.cookie_value("MISSING") is None
    client.close()


def test_google_cookies_only_returns_google_domain():
    client = _client_with_cookies()
    cookies = client.google_cookies()
    assert set(cookies) == {"SAPISID", "SID"}
    client.close()


# -- lookup --------------------------------------------------------------

def test_missing_session_is_skipped():
    from ghosttrack.modules.google import lookup

    client = HttpClient(cookies_path="C:/definitely/not/here.txt")
    report = lookup(client, EMAIL, key="k")
    assert any(f.status == Status.SKIPPED for f in report.findings)
    assert "SAPISID" in report.findings[0].note
    client.close()


def test_missing_key_is_skipped():
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    report = lookup(client, EMAIL, key=None)
    assert any(f.status == Status.SKIPPED for f in report.findings)
    assert "API key" in report.findings[-1].note
    client.close()


def test_bad_email_rejected_before_network():
    from ghosttrack.modules.google import lookup

    stub = _Stub(_ok("{}"))
    report = lookup(stub, "not-an-email", key="k")
    assert report.errors
    assert stub.calls == []


def test_account_found_reports_gaia_id():
    from ghosttrack.modules.google import lookup

    body = ('{"people": {"123": {"personId": "123", '
            '"name": [{"displayName": "Someone"}]}}}')
    client = _client_with_cookies()
    stub = _stub_wrapper(_ok(body), client)
    report = lookup(stub, EMAIL, key="k")
    client.close()

    assert not report.errors
    assert _value(report, "Gaia ID") == "123"
    assert _value(report, "Display name") == "Someone"


def test_empty_people_means_no_account():
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    report = lookup(_stub_wrapper(_ok('{"people": {}}'), client), EMAIL, key="k")
    client.close()
    assert any(f.status == Status.NOT_FOUND for f in report.findings)


def test_rejected_session_is_an_error_not_a_miss():
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    report = lookup(_stub_wrapper(_ok("{}", status=401), client), EMAIL, key="k")
    client.close()
    assert report.errors
    assert "rejected" in report.errors[0].note


def test_request_carries_host_and_signature():
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    stub = _Stub(_ok('{"people": {}}'))
    stub.has_session_for = client.has_session_for
    stub.cookie_value = client.cookie_value
    stub.google_cookies = client.google_cookies
    lookup(stub, EMAIL, key="k")
    client.close()

    _, kwargs = stub.calls[0]
    headers = kwargs["headers"]
    assert headers["Host"] == HOST
    assert headers["X-Goog-Api-Key"] == "k"
    assert headers["Authorization"].startswith("SAPISIDHASH ")
    assert kwargs["cookies"]["SAPISID"] == "secret-value"


def _stub_wrapper(response: Response, client: HttpClient) -> "_Stub":
    """Give the stub the cookie helpers of the real client."""
    stub = _Stub(response)
    stub.has_session_for = client.has_session_for
    stub.cookie_value = client.cookie_value
    stub.google_cookies = client.google_cookies
    return stub


# -- details parsing -----------------------------------------------------

DETAILS_BODY = """
{
  "people": {
    "10423": {
      "personId": "10423",
      "name": [{"displayName": "Someone Real", "metadata": {"container": "PROFILE"}}],
      "photo": [{"url": "https://lh3.example/photo.jpg", "isDefault": false,
                 "metadata": {"container": "PROFILE"}}],
      "coverPhoto": [{"imageUrl": "https://lh3.example/cover=s800", 
                      "metadata": {"container": "PROFILE"}}],
      "email": [{"value": "someone@gmail.com", "metadata": {"container": "ACCOUNT"}},
                {"value": "other@example.com", "metadata": {"container": "CONTACT"}}],
      "inAppReachability": [
        {"appType": "GOOGLE_PHOTOS", "metadata": {"container": "PROFILE"}},
        {"appType": "GOOGLE_MAPS", "metadata": {"container": "PROFILE"}}
      ],
      "metadata": {"identityInfo": {"sourceIds": [
        {"container": "PROFILE", "lastUpdatedMicros": "1700000000000000"}
      ]}}
    }
  }
}
"""


def _details_report():
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    stub = _stub_wrapper(_ok(DETAILS_BODY), client)
    report = lookup(stub, EMAIL, key="k")
    client.close()
    return report


def _value(report, field):
    return next(f for f in report.findings if f.source == field).data["value"]


def test_details_requests_the_full_mask():
    client = _client_with_cookies()
    stub = _stub_wrapper(_ok(DETAILS_BODY), client)
    from ghosttrack.modules.google import lookup

    lookup(stub, EMAIL, key="k")
    client.close()

    _, kwargs = stub.calls[0]
    keys = [k for k, _ in kwargs["params"]]
    assert keys.count("requestMask.includeField.paths") >= 5
    assert "requestMask.includeContainer" in keys
    assert ("coreIdParams.enablePrivateNames", "true") in kwargs["params"]


def test_details_parses_name_and_photos():
    report = _details_report()
    assert _value(report, "Display name") == "Someone Real"
    assert _value(report, "Profile photo").startswith("https://")
    # the size token must be trimmed, as GHunt does
    assert _value(report, "Cover photo") == "https://lh3.example/cover"


def test_details_lists_other_emails_only():
    report = _details_report()
    assert _value(report, "Other emails") == ["other@example.com"]


def test_details_lists_reachable_apps():
    report = _details_report()
    apps = _value(report, "Reachable on")
    assert "Google Photos" in apps and "Google Maps" in apps


def test_details_reports_profile_update_time():
    report = _details_report()
    assert _value(report, "Profile updated").startswith("2023-11-1")


def test_no_details_skips_enrichment():
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    stub = _stub_wrapper(_ok(DETAILS_BODY), client)
    report = lookup(stub, EMAIL, key="k", details=False)
    client.close()

    sources = {f.source for f in report.findings}
    assert "Gaia ID" in sources
    assert "Display name" not in sources
    _, kwargs = stub.calls[0]
    keys = [k for k, _ in kwargs["params"]]
    assert keys.count("requestMask.includeField.paths") == 1


# -- key file ------------------------------------------------------------

def test_key_file_supplies_key_and_origin(tmp_path, monkeypatch):
    from ghosttrack import config

    keys = tmp_path / "keys.yaml"
    keys.write_text(
        'google:\n  photos:\n    key: "from-file"\n'
        '    origin: "https://photos.google.com"\n',
        encoding="utf-8")
    monkeypatch.setattr(config, "KEYS_FILE", keys)
    monkeypatch.setattr(config, "_keys_cache", None)

    key, origin = config.key_for("photos")
    assert key == "from-file"
    assert origin == "https://photos.google.com"


def test_missing_key_file_is_empty_not_fatal(tmp_path, monkeypatch):
    from ghosttrack import config

    monkeypatch.setattr(config, "KEYS_FILE", tmp_path / "nope.yaml")
    monkeypatch.setattr(config, "_keys_cache", None)
    assert config.key_for("photos") == (None, None)


# -- binary photo download ----------------------------------------------

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00binary-garbage\xff\xd9"


class _TwoStub(_Stub):
    """First call returns the people payload, later calls return image bytes."""

    def __init__(self, body: str, image: bytes):
        super().__init__(_ok(body))
        self.image = image

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if kwargs.get("raw"):
            return Response(ok=True, status_code=200, url=url, content=self.image)
        return self.response


def test_photo_download_writes_exact_bytes(tmp_path):
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    stub = _TwoStub(DETAILS_BODY, JPEG)
    stub.has_session_for = client.has_session_for
    stub.cookie_value = client.cookie_value
    stub.google_cookies = client.google_cookies

    target = tmp_path / "photo.jpg"
    report = lookup(stub, EMAIL, key="k", save_photo=str(target))
    client.close()

    assert target.read_bytes() == JPEG
    assert _value(report, "Photo file") == str(target)


def test_photo_download_failure_is_reported_not_hidden(tmp_path):
    from ghosttrack.modules.google import lookup

    client = _client_with_cookies()
    stub = _TwoStub(DETAILS_BODY, b"")
    stub.has_session_for = client.has_session_for
    stub.cookie_value = client.cookie_value
    stub.google_cookies = client.google_cookies

    report = lookup(stub, EMAIL, key="k", save_photo=str(tmp_path / "p.jpg"))
    client.close()

    finding = next(f for f in report.findings if f.source == "Photo file")
    assert finding.status == Status.ERROR
    assert "could not download" in finding.note
