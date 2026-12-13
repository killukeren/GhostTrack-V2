"""BSSID geolocation tests.

The only GHunt capability that works without a Google login. These tests use a
stub client, so nothing leaves the machine.
"""

from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.bssid import _DECOY_MAC, lookup, normalize_mac, payload

MAC = "aa:bb:cc:dd:ee:ff"


class _Stub:
    def __init__(self, response: Response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def _ok(data: str, status: int = 200) -> Response:
    return Response(ok=True, status_code=status, url="local", text=data)


def value(report, field):
    return next(f for f in report.findings if f.source == field).data["value"]


# -- helpers -------------------------------------------------------------

def test_normalize_accepts_common_formats():
    assert normalize_mac(MAC) == MAC
    assert normalize_mac("AA-BB-CC-DD-EE-FF") == MAC
    assert normalize_mac("aabbccddeeff") == MAC
    assert normalize_mac("aa.bb.cc.dd.ee.ff") == MAC


def test_normalize_rejects_garbage():
    assert normalize_mac("zzz") is None
    assert normalize_mac("aa:bb:cc") is None
    assert normalize_mac("") is None


def test_payload_disables_ip_and_adds_decoy():
    body = payload(MAC)
    assert body["considerIp"] is False
    macs = [entry["macAddress"] for entry in body["wifiAccessPoints"]]
    assert _DECOY_MAC in macs
    assert MAC in macs


# -- lookup --------------------------------------------------------------

def test_without_key_is_skipped_not_guessed():
    report = lookup(_Stub(_ok("{}")), MAC, key=None)
    skipped = [f for f in report.findings if f.status == Status.SKIPPED]
    assert skipped and "API key" in skipped[0].note


def test_invalid_mac_returns_error_without_network():
    client = _Stub(_ok("{}"))
    report = lookup(client, "nope", key="k")
    assert report.errors
    assert client.calls == []


def test_success_parses_location_and_accuracy():
    body = '{"location": {"lat": -6.2, "lng": 106.8}, "accuracy": 35.0}'
    report = lookup(_Stub(_ok(body)), MAC, key="k")
    assert not report.errors
    assert value(report, "Latitude") == -6.2
    assert value(report, "Longitude") == 106.8
    assert value(report, "Accuracy") == "35.0 m"
    assert "maps" in value(report, "Maps")


def test_key_is_sent_as_query_parameter():
    client = _Stub(_ok('{"location": {"lat": 1, "lng": 2}, "accuracy": 10}'))
    lookup(client, MAC, key="secret")
    _, kwargs = client.calls[0]
    assert kwargs["params"] == {"key": "secret"}


def test_unknown_access_point_is_not_found():
    report = lookup(_Stub(_ok("{}", status=404)), MAC, key="k")
    assert report.errors == []
    assert any(f.status == Status.NOT_FOUND for f in report.findings)


def test_forbidden_key_reports_api_message():
    body = '{"error": {"code": 403, "message": "The provided API key is invalid"}}'
    report = lookup(_Stub(_ok(body, status=403)), MAC, key="bad")
    assert report.errors
    assert "invalid" in report.errors[0].note


def test_response_without_location_is_not_found():
    report = lookup(_Stub(_ok("{}")), MAC, key="k")
    assert any(f.status == Status.NOT_FOUND for f in report.findings)


def test_disclaimer_names_the_source():
    body = '{"location": {"lat": 1, "lng": 2}, "accuracy": 5}'
    report = lookup(_Stub(_ok(body)), MAC, key="k")
    assert "access point database" in report.meta["disclaimer"]
