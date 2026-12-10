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
