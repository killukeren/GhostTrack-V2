"""Extract GPS coordinates and camera metadata from a photo's EXIF data."""
from __future__ import annotations

import argparse
import struct
from dataclasses import dataclass, field
from pathlib import Path

from ghosttrack.core import ui
from ghosttrack.services import export, geoip, mapgen, mapserver

NAME = "exif"
TITLE = "Photo EXIF GPS"
HELP = "read GPS coordinates from a photo's metadata"

_GPS_IFD, _EXIF_IFD = 0x8825, 0x8769


class ExifError(Exception):
    pass


@dataclass
class ExifResult:
    path: Path
    lat: float | None = None
    lon: float | None = None
    altitude: float | None = None
    meta: dict[str, str] = field(default_factory=dict)

    @property
    def has_gps(self) -> bool:
        return self.lat is not None and self.lon is not None


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("image", help="path to a JPEG/TIFF/HEIC photo")
    parser.add_argument("--map", action="store_true", help="write an interactive HTML map")
    parser.add_argument("--open", action="store_true", help="open the map in a browser")


def _dms_to_deg(dms, ref) -> float:
    try:
        deg, minutes, seconds = (float(x) for x in dms)
    except (TypeError, ValueError) as exc:
        raise ExifError("malformed GPS data") from exc
    value = deg + minutes / 60 + seconds / 3600
    return -value if str(ref).upper() in ("S", "W") else value


def extract(path: str | Path) -> ExifResult:
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:
        raise ExifError("Pillow is required: pip install Pillow") from exc
    path = Path(path).expanduser()
    if not path.is_file():
        raise ExifError(f"not a file: {path}")
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            gps = dict(exif.get_ifd(_GPS_IFD)) if exif else {}
            sub = dict(exif.get_ifd(_EXIF_IFD)) if exif else {}
            base = dict(exif) if exif else {}
    except Image.DecompressionBombError as exc:
        raise ExifError("image is too large to open safely") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, struct.error) as exc:
        raise ExifError(f"not a readable image: {exc}") from exc

    result = ExifResult(path=path)
    for label, tag, source in (("Camera make", 271, base), ("Camera model", 272, base),
                               ("Software", 305, base), ("Modified", 306, base),
                               ("Taken", 36867, sub)):
        if source.get(tag):
            result.meta[label] = str(source[tag]).strip("\x00 ")
    if gps.get(2) and gps.get(4):
        result.lat = _dms_to_deg(gps[2], gps.get(1, "N"))
        result.lon = _dms_to_deg(gps[4], gps.get(3, "E"))
        if not (-90 <= result.lat <= 90 and -180 <= result.lon <= 180):
            raise ExifError("GPS coordinates are out of range")
        if gps.get(6) is not None:
            alt = float(gps[6])
            result.altitude = -alt if gps.get(5) in (1, b"\x01") else alt
    return result


def run(args: argparse.Namespace) -> int:
    try:
        result = extract(args.image)
    except ExifError as exc:
        ui.error(str(exc))
        return 1
    ui.header("PHOTO EXIF INFORMATION")
    print()
    ui.kv("File", result.path.name)
    for label, value in result.meta.items():
        ui.kv(label, value)
    if not result.has_gps:
        ui.warn("No GPS data in this photo (many apps strip it when sharing).")
        return 0
    ui.kv("Latitude", f"{result.lat:.6f}")
    ui.kv("Longitude", f"{result.lon:.6f}")
    if result.altitude is not None:
        ui.kv("Altitude", f"{result.altitude:.1f} m")
    ui.kv("Google Maps", geoip.maps_url(result.lat, result.lon, 17))
    ui.kv("OpenStreetMap", geoip.osm_url(result.lat, result.lon, 17))
    if args.map or args.open:
        point = {"label": result.path.name, "lat": result.lat, "lon": result.lon,
                 "lines": [f"{k}: {v}" for k, v in result.meta.items()]}
        path = mapgen.write_map([point], f"Photo {result.path.name}", result.path.stem)
        ui.ok(f"Map saved : {path}")
    export.log_history("exif", str(result.path), f"{result.lat:.5f},{result.lon:.5f}")
    if args.open:
        mapserver.serve_and_open(path, ui.ok)
    return 0


def interactive() -> None:
    image = ui.prompt("Path to photo :").strip("'\"")
    if not Path(image).expanduser().is_file():
        ui.error(f"not a file: {image}")
        return
    want = ui.confirm("Generate interactive map?", default=True)
    run(argparse.Namespace(image=image, map=want, open=want and ui.confirm("Open it in your browser?")))
