"""Generate a standalone interactive Leaflet/OpenStreetMap HTML page."""
from __future__ import annotations

import json
import re
from datetime import datetime
from html import escape
from pathlib import Path

from ghosttrack.core.config import output_dir, private_dir, private_file

_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
 integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
 integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
<style>html,body{height:100%;margin:0;font-family:system-ui,sans-serif}
#bar{padding:8px 14px;background:#111;color:#eee;font-size:14px}
#map{height:calc(100% - 36px)}</style></head>
<body><div id="bar">__TITLE__ &mdash; GhostTrack</div><div id="map"></div>
<script>
const points = __POINTS__;
const map = L.map('map');
// OpenStreetMap is the default. Its tile servers require a Referer, so open the
// map with `--open` (served from http://127.0.0.1) instead of double-clicking a
// file:// page. CARTO is offered as an alternative layer.
const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  {maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'}).addTo(map);
const carto = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',
  {maxZoom: 19, subdomains: 'abcd', attribution: '&copy; OpenStreetMap contributors &copy; CARTO'});
L.control.layers({'OpenStreetMap': osm, 'CARTO Voyager': carto}).addTo(map);
const group = [];
points.forEach(p => {
  const m = L.marker([p.lat, p.lon]).addTo(map);
  m.bindPopup(p.popup);
  group.push(m);
  if (p.radius_m) L.circle([p.lat, p.lon], {radius: p.radius_m, color: '#e63946', weight: 1, fillOpacity: 0.08}).addTo(map);
});
if (group.length === 1) { map.setView([points[0].lat, points[0].lon], points[0].radius_m ? 10 : 15); group[0].openPopup(); }
else map.fitBounds(L.featureGroup(group).getBounds().pad(0.3));
</script></body></html>
"""


def build_html(points: list[dict], title: str) -> str:
    """Render the map. ``points`` need lat, lon, label; optional lines, radius_m."""
    safe = []
    for p in points:
        lines = [f"<b>{escape(str(p['label']))}</b>"]
        lines += [escape(str(x)) for x in p.get("lines", []) if x]
        lines.append(f"{float(p['lat']):.6f}, {float(p['lon']):.6f}")
        safe.append({"lat": float(p["lat"]), "lon": float(p["lon"]),
                     "popup": "<br>".join(lines), "radius_m": p.get("radius_m", 0)})
    payload = json.dumps(safe).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return _TEMPLATE.replace("__TITLE__", escape(title)).replace("__POINTS__", payload)


def write_map(points: list[dict], title: str, name: str, directory: Path | None = None) -> Path:
    directory = private_dir(directory) if directory else output_dir()
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:60] or "map"
    path = directory / f"map_{slug}_{datetime.now():%Y%m%d_%H%M%S}.html"
    path.write_text(build_html(points, title), encoding="utf-8")
    return private_file(path)
