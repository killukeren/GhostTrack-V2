"""IP precision tests.

Old bug: `lat = int(ip_data['latitude'])` truncated coordinates to whole
degrees (~111 km). These tests lock the precision in place.
"""

import ipaddress

from ghosttrack.modules import ip as ip_mod


def test_maps_url_keeps_decimal_precision():
    url = ip_mod._maps_url(34.0522, -118.2437)
    assert "34.052200" in url
    assert "-118.243700" in url
    assert "34,-118" not in url  # the old truncation must not reappear


def test_as_float_accepts_string_numbers():
    assert ip_mod._as_float("51.5074") == 51.5074
    assert ip_mod._as_float(None) is None
    assert ip_mod._as_float("n/a") is None


def test_private_ranges_detected():
    for addr in ("10.1.2.3", "192.168.1.1", "127.0.0.1", "169.254.1.1",
                 "100.64.0.1", "::1", "fe80::1", "fd00::1"):
        assert ip_mod._is_private(addr), addr


def test_public_addresses_not_marked_private():
    for addr in ("8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"):
        assert not ip_mod._is_private(addr), addr


class _StubClient:
    """Fake client: never touches the network."""

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def get(self, url, **kwargs):
        from ghosttrack.http import Response

        self.calls += 1
        return Response(ok=True, status_code=200, url=url,
                        text=__import__("json").dumps(self.payload))


def test_invalid_ip_returns_error_without_network():
    client = _StubClient({})
    report = ip_mod.lookup(client, "999.999.999.999")
    assert client.calls == 0
    assert report.errors


def test_private_ip_skips_geo_lookup():
    client = _StubClient({})
    report = ip_mod.lookup(client, "192.168.1.10")
    assert client.calls == 0
    assert any(f.status == "skipped" for f in report.findings)


def test_geo_precision_survives_full_lookup():
    payload = {
        "success": True,
        "ip": "8.8.8.8",
        "type": "IPv4",
        "country": "United States",
        "country_code": "US",
        "region": "California",
        "city": "Mountain View",
        "latitude": 37.40599,
        "longitude": -122.078514,
        "connection": {"asn": 15169, "org": "Google LLC", "isp": "Google"},
        "timezone": {"id": "America/Los_Angeles"},
    }
    report = ip_mod.lookup(_StubClient(payload), "8.8.8.8")
    lat = next(f for f in report.findings if f.source == "Latitude")
    lon = next(f for f in report.findings if f.source == "Longitude")
    assert lat.data["value"] == 37.40599
    assert lon.data["value"] == -122.078514


def test_ipv6_public_address_parses():
    addr = ipaddress.ip_address("2606:4700:4700::1111")
    assert addr.version == 6
    assert not ip_mod._is_private(str(addr))
