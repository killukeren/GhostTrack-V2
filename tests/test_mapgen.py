import pytest

from ghosttrack.services import mapgen


def test_html_escapes_hostile_labels():
    html = mapgen.build_html([{"label": "</script><img src=x onerror=alert(1)>", "lat": 1, "lon": 2,
                               "lines": ["<b>x</b>"]}], "<t>")
    assert "</script><img" not in html
    assert "<img src=x" not in html
    assert "&lt;t&gt;" in html


def test_write_map(tmp_path):
    path = mapgen.write_map([{"label": "a", "lat": 1.0, "lon": 2.0}], "T", "8.8.8.8", tmp_path)
    assert path.suffix == ".html" and "leaflet" in path.read_text()


def test_osm_is_default_layer_and_carto_optional():
    html = mapgen.build_html([{"label": "a", "lat": 1, "lon": 2}], "T")
    assert html.index("tile.openstreetmap.org") < html.index("basemaps.cartocdn.com")
    assert ".addTo(map);\nconst carto" in html  # only OSM is added by default


def test_local_server_serves_only_the_map(tmp_path):
    import urllib.error
    import urllib.request

    from ghosttrack.services import mapserver
    secret = tmp_path / "secret.txt"
    secret.write_text("nope")
    page = mapgen.write_map([{"label": "a", "lat": 1.0, "lon": 2.0}], "T", "x", tmp_path)
    server, url = mapserver.start(page)
    try:
        assert url.startswith("http://127.0.0.1:")
        assert b"leaflet" in urllib.request.urlopen(url, timeout=5).read()
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url.rsplit("/", 1)[0] + "/secret.txt", timeout=5)
        assert e.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
