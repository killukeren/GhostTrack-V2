import pytest

from ghosttrack.core import http
from ghosttrack.services import export, geoip
from ghosttrack.services.geoip import GeoError, GeoResult


def make(provider, lat, lon, **kw):
    return GeoResult(provider=provider, ip="8.8.4.4", lat=lat, lon=lon, **kw)


def test_haversine_known_distance():
    # Jakarta -> Singapore is roughly 890 km
    assert 860 < geoip.haversine_km(-6.2088, 106.8456, 1.3521, 103.8198) < 920
    assert geoip.haversine_km(10, 10, 10, 10) == 0


def test_maps_url_keeps_decimal_precision():
    # the old script cut coordinates with int()
    assert "37.339394,-121.894955" in geoip.maps_url(37.3393939, -121.8949553)


@pytest.mark.parametrize("bad", ["192.168.1.1", "127.0.0.1", "10.0.0.5", "::1"])
def test_private_addresses_rejected(bad):
    with pytest.raises(GeoError):
        geoip.resolve_target(bad)


def test_invalid_host_rejected():
    with pytest.raises(GeoError):
        geoip.resolve_target("not a host!")


def test_public_ip_passthrough():
    assert geoip.resolve_target("8.8.8.8") == ("8.8.8.8", None)


def test_lookup_cross_checks_and_survives_provider_failure():
    def ok_a(ip): return make("a", 1.0, 103.0, city="X")
    def ok_b(ip): return make("b", 1.1, 103.1)
    def boom(ip): raise http.HttpError("timeout")
    report = geoip.lookup("8.8.8.8", {"a": ok_a, "b": ok_b, "c": boom})
    assert [r.provider for r in report.results] == ["a", "b"]
    assert "c" in report.errors
    assert report.confidence == "high"


def test_lookup_low_confidence_when_providers_disagree():
    report = geoip.lookup("8.8.8.8", {"a": lambda ip: make("a", 10, 10),
                                      "b": lambda ip: make("b", 40, 100)})
    assert report.confidence == "low"


def test_lookup_all_failed():
    def boom(ip): raise GeoError("nope")
    with pytest.raises(GeoError):
        geoip.lookup("8.8.8.8", {"a": boom})


def test_export_roundtrip(tmp_path):
    report = geoip.lookup("8.8.8.8", {"a": lambda ip: make("a", 1.5, 2.5, city="C")})
    for fmt in export.FORMATS:
        path = export.write_export(report, fmt, tmp_path)
        assert path.exists() and path.stat().st_size > 0
    gj = export.to_geojson(report)
    assert gj["features"][0]["geometry"]["coordinates"] == [2.5, 1.5]  # lon, lat
    with pytest.raises(ValueError):
        export.write_export(report, "xml", tmp_path)


def test_history_roundtrip():
    export.log_history("ip", "1.1.1.1", "x")
    export.log_history("ip", "2.2.2.2", "y")
    assert [e["query"] for e in export.read_history()] == ["1.1.1.1", "2.2.2.2"]


@pytest.mark.parametrize("lat,lon", [(float("nan"), 1.0), (95.0, 10.0), (10.0, 190.0), (0.0, 0.0)])
def test_unusable_provider_coordinates_are_dropped(lat, lon):
    good = lambda ip: make("good", 1.0, 103.0)
    bad = lambda ip: make("bad", lat, lon)
    report = geoip.lookup("8.8.8.8", {"good": good, "bad": bad})
    assert [r.provider for r in report.results] == ["good"]
    assert "bad" in report.errors
