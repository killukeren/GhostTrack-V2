"""IP / domain tracker: multi-provider lookup, comparison, map and export."""
from __future__ import annotations

import argparse
import json
import sys

from ghosttrack.core import ui
from ghosttrack.services import export, geoip, mapgen, mapserver

NAME = "ip"
TITLE = "IP Tracker"
HELP = "geolocate an IP address or domain (blank = your own IP)"


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("target", nargs="?", default="", help="IP address or domain")
    parser.add_argument("--map", action="store_true", help="write an interactive HTML map")
    parser.add_argument("--open", action="store_true", help="serve the map locally and open it in a browser (implies --map)")
    parser.add_argument("--export", choices=export.FORMATS, help="export the result")
    parser.add_argument("--json", action="store_true", help="print raw JSON and nothing else")


def _points(report: geoip.LookupReport) -> list[dict]:
    return [{"label": f"{r.provider}: {r.place}", "lat": r.lat, "lon": r.lon,
             "lines": [f"IP {r.ip}", f"ISP {r.isp}" if r.isp else "", "IP geolocation is approximate"],
             "radius_m": 25000} for r in report.results]


def render(report: geoip.LookupReport) -> None:
    p = report.primary
    ui.header("SHOW INFORMATION IP ADDRESS")
    print()
    if report.hostname:
        ui.kv("Hostname", report.hostname)
    ui.kv("IP target", report.ip)
    ui.kv("Country", f"{p.country} ({p.country_code})")
    ui.kv("Region", p.region)
    ui.kv("City", p.city)
    ui.kv("Postal", p.postal)
    ui.kv("Latitude", f"{p.lat:.6f}")
    ui.kv("Longitude", f"{p.lon:.6f}")
    ui.kv("Google Maps", geoip.maps_url(p.lat, p.lon))
    ui.kv("OpenStreetMap", geoip.osm_url(p.lat, p.lon))
    ui.kv("Timezone", p.timezone)
    ui.kv("ASN", p.asn)
    ui.kv("ORG", p.org)
    ui.kv("ISP", p.isp)
    for label, value in p.details.items():
        if value not in (None, ""):
            ui.kv(label, value)

    if len(report.results) > 1 or report.errors:
        ui.header("PROVIDER COMPARISON")
        for r in report.results:
            dist = geoip.haversine_km(p.lat, p.lon, r.lat, r.lon)
            ui.kv(r.provider, f"{r.place}  ({r.lat:.4f}, {r.lon:.4f})  +{dist:.0f} km")
        for name, err in report.errors.items():
            ui.kv(name, f"unavailable - {err}")
        spread = f", max spread {report.spread_km:.0f} km" if report.spread_km is not None else ""
        ui.kv("Confidence", f"{report.confidence}{spread}")
    ui.warn("IP geolocation is city/ISP level, not an exact address.")


def _finish(report: geoip.LookupReport, *, want_map: bool, open_map: bool, fmt: str | None) -> None:
    if want_map or open_map:
        path = mapgen.write_map(_points(report), f"IP {report.ip}", report.ip)
        ui.ok(f"Map saved : {path}")
    if fmt:
        ui.ok(f"Export saved : {export.write_export(report, fmt)}")
    place = report.primary.place
    export.log_history("ip", report.target, place if report.target == report.ip else f"{report.ip}, {place}")
    if want_map or open_map:
        if open_map:
            mapserver.serve_and_open(path, ui.ok)
        else:
            ui.info("Tip: re-run with --open to view it (tiles need a local server, not file://).")


def run(args: argparse.Namespace) -> int:
    try:
        report = geoip.lookup(args.target)
    except geoip.GeoError as exc:
        ui.error(str(exc), file=sys.stderr if args.json else None)
        return 1
    if args.json:
        print(json.dumps(export.to_dict(report), indent=2, ensure_ascii=False))
        return 0
    render(report)
    _finish(report, want_map=args.map, open_map=args.open, fmt=args.export)
    return 0


def interactive() -> None:
    target = ui.prompt("Enter IP or domain (blank = your own IP) :")
    ui.info("Querying providers...")
    try:
        report = geoip.lookup(target)
    except geoip.GeoError as exc:
        ui.error(str(exc))
        return
    render(report)
    want_map = ui.confirm("Generate interactive map?", default=True)
    open_map = want_map and ui.confirm("Open it in your browser?")
    fmt = ui.prompt(f"Export result? ({'/'.join(export.FORMATS)}/none) :").lower()
    fmt = fmt if fmt in export.FORMATS else None
    _finish(report, want_map=want_map, open_map=open_map, fmt=fmt)
