"""Export results (JSON / CSV / GeoJSON) and keep a lookup history."""
from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from ghosttrack.core import config
from ghosttrack.core.config import history_file, output_dir, private_dir, private_file
from ghosttrack.services.geoip import GeoResult, LookupReport

FORMATS = ("json", "csv", "geojson")
_FIELDS = ["provider", "ip", "lat", "lon", "city", "region", "country", "country_code",
           "postal", "timezone", "isp", "org", "asn"]


def _csv_safe(value: object) -> object:
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _rows(report: LookupReport) -> list[dict]:
    return [{k: _csv_safe(v) for k, v in asdict(r).items() if k in _FIELDS} for r in report.results]


def to_dict(report: LookupReport) -> dict:
    return {
        "target": report.target, "ip": report.ip, "hostname": report.hostname,
        "confidence": report.confidence, "spread_km": report.spread_km,
        "results": [asdict(r) for r in report.results], "errors": report.errors,
    }


def to_geojson(report: LookupReport) -> dict:
    def feature(r: GeoResult) -> dict:
        props = {k: v for k, v in asdict(r).items() if k not in ("lat", "lon", "details")}
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "Point", "coordinates": [r.lon, r.lat]}}
    return {"type": "FeatureCollection", "features": [feature(r) for r in report.results]}


def write_export(report: LookupReport, fmt: str, directory: Path | None = None) -> Path:
    if fmt not in FORMATS:
        raise ValueError(f"unsupported format '{fmt}' (choose from {', '.join(FORMATS)})")
    directory = private_dir(directory) if directory else output_dir()
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", report.target).strip("_")[:60] or "lookup"
    ext = "geojson" if fmt == "geojson" else fmt
    path = directory / f"ip_{slug}_{datetime.now():%Y%m%d_%H%M%S}.{ext}"
    if fmt == "json":
        path.write_text(json.dumps(to_dict(report), indent=2, ensure_ascii=False), encoding="utf-8")
    elif fmt == "geojson":
        path.write_text(json.dumps(to_geojson(report), indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_FIELDS)
            writer.writeheader()
            writer.writerows(_rows(report))
    return private_file(path)


def log_history(kind: str, query: str, summary: str) -> None:
    if not config.HISTORY_ENABLED:
        return
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "type": kind, "query": query, "summary": summary}
    try:
        path = history_file()
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        private_file(path)
    except OSError:
        pass


def read_history(limit: int = 20) -> list[dict]:
    limit = max(1, min(limit, 1000))
    path = history_file()
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return entries


def clear_history() -> int:
    path = history_file()
    if not path.exists():
        return 0
    count = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    path.unlink()
    return count
