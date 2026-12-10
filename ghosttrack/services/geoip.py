"""IP geolocation across several providers, with cross-checking."""
from __future__ import annotations

import ipaddress
import math
import os
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from ghosttrack.core import http


class GeoError(Exception):
    """Raised for invalid targets or provider failures."""


@dataclass
class GeoResult:
    provider: str
    ip: str
    lat: float
    lon: float
    city: str = ""
    region: str = ""
    country: str = ""
    country_code: str = ""
    postal: str = ""
    timezone: str = ""
    isp: str = ""
    org: str = ""
    asn: str = ""
    details: dict[str, object] = field(default_factory=dict)

    @property
    def place(self) -> str:
        parts = [p for p in (self.city, self.region, self.country) if p]
        return ", ".join(parts) or "unknown"


@dataclass
class LookupReport:
    target: str
    ip: str
    hostname: str | None
    results: list[GeoResult]
    errors: dict[str, str]
    spread_km: float | None
    confidence: str

    @property
    def primary(self) -> GeoResult:
        return self.results[0]


# --------------------------------------------------------------------------- math

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def maps_url(lat: float, lon: float, zoom: int = 11) -> str:
    return f"https://www.google.com/maps/@{lat:.6f},{lon:.6f},{zoom}z"


def osm_url(lat: float, lon: float, zoom: int = 11) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map={zoom}/{lat:.6f}/{lon:.6f}"


# ------------------------------------------------------------------------ targets

_HOST_RE = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9_]([A-Za-z0-9_-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")


def public_ip() -> str:
    """Return this machine's public IP address."""
    last: Exception | None = None
    for url in ("https://api.ipify.org?format=json", "https://ipwho.is/"):
        try:
            data = http.get_json(url)
            value = data.get("ip")
            if value:
                return str(ipaddress.ip_address(value))
        except (http.HttpError, ValueError) as exc:
            last = exc
    raise GeoError(f"could not determine your public IP ({last})")


def resolve_target(target: str) -> tuple[str, str | None]:
    """Turn user input (IP, hostname or blank) into ``(ip, hostname_or_None)``."""
    target = target.strip()
    if not target:
        return public_ip(), None
    try:
        addr = ipaddress.ip_address(target)
    except ValueError:
        addr = None
    if addr is not None:
        if not addr.is_global:
            raise GeoError(f"{target} is a private/reserved address and has no public location")
        return str(addr), None
    host = target.removeprefix("http://").removeprefix("https://").split("/")[0].split(":")[0]
    if not _HOST_RE.match(host):
        raise GeoError(f"'{target}' is not a valid IP address or hostname")
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise GeoError(f"could not resolve {host}: {exc.strerror or exc}") from exc
    addrs = sorted({i[4][0] for i in infos}, key=lambda a: ":" in a)  # prefer IPv4
    for candidate in addrs:
        if ipaddress.ip_address(candidate).is_global:
            return candidate, host
    raise GeoError(f"{host} resolves only to private/reserved addresses")


# ---------------------------------------------------------------------- providers

def _f(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise GeoError("provider returned no coordinates") from exc


def _ipwhois(ip: str) -> GeoResult:
    d = http.get_json(f"https://ipwho.is/{ip}")
    if not d.get("success", False):
        raise GeoError(d.get("message", "lookup failed"))
    conn, tz = d.get("connection") or {}, d.get("timezone") or {}
    details = {
        "Type IP": d.get("type"), "Continent": d.get("continent"),
        "Continent Code": d.get("continent_code"), "Region Code": d.get("region_code"),
        "EU": d.get("is_eu"), "Calling Code": d.get("calling_code"),
        "Capital": d.get("capital"), "Borders": d.get("borders"),
        "Country Flag": (d.get("flag") or {}).get("emoji"),
        "Domain": conn.get("domain"), "Timezone ABBR": tz.get("abbr"),
        "DST": tz.get("is_dst"), "UTC Offset": tz.get("utc"),
        "Current Time": tz.get("current_time"),
    }
    return GeoResult(
        provider="ipwho.is", ip=ip, lat=_f(d.get("latitude")), lon=_f(d.get("longitude")),
        city=d.get("city") or "", region=d.get("region") or "", country=d.get("country") or "",
        country_code=d.get("country_code") or "", postal=str(d.get("postal") or ""),
        timezone=tz.get("id") or "", isp=conn.get("isp") or "", org=conn.get("org") or "",
        asn=str(conn.get("asn") or ""), details=details)


def _ipapi(ip: str) -> GeoResult:
    # ip-api.com's free tier is HTTP only.
    d = http.get_json(f"http://ip-api.com/json/{ip}")
    if d.get("status") != "success":
        raise GeoError(d.get("message", "lookup failed"))
    return GeoResult(
        provider="ip-api.com", ip=ip, lat=_f(d.get("lat")), lon=_f(d.get("lon")),
        city=d.get("city") or "", region=d.get("regionName") or "", country=d.get("country") or "",
        country_code=d.get("countryCode") or "", postal=str(d.get("zip") or ""),
        timezone=d.get("timezone") or "", isp=d.get("isp") or "", org=d.get("org") or "",
        asn=d.get("as") or "")


def _ipinfo(ip: str) -> GeoResult:
    headers = {}
    token = os.environ.get("IPINFO_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    d = http.get_json(f"https://ipinfo.io/{ip}/json", headers=headers)
    if d.get("bogon"):
        raise GeoError("bogon address")
    try:
        lat, lon = (float(x) for x in str(d.get("loc", "")).split(","))
    except ValueError as exc:
        raise GeoError("provider returned no coordinates") from exc
    org = d.get("org") or ""
    asn, _, name = org.partition(" ")
    return GeoResult(
        provider="ipinfo.io", ip=ip, lat=lat, lon=lon, city=d.get("city") or "",
        region=d.get("region") or "", country=d.get("country") or "",
        country_code=d.get("country") or "", postal=str(d.get("postal") or ""),
        timezone=d.get("timezone") or "", isp=name, org=name, asn=asn)


PROVIDERS: dict[str, Callable[[str], GeoResult]] = {
    "ipwho.is": _ipwhois,
    "ip-api.com": _ipapi,
    "ipinfo.io": _ipinfo,
}


# ------------------------------------------------------------------------ lookup

def _confidence(results: list[GeoResult]) -> tuple[float | None, str]:
    if len(results) < 2:
        return None, "single source"
    spread = max(haversine_km(a.lat, a.lon, b.lat, b.lon)
                 for i, a in enumerate(results) for b in results[i + 1:])
    if spread <= 50:
        return spread, "high"
    if spread <= 250:
        return spread, "medium"
    return spread, "low"


def lookup(target: str, providers: dict[str, Callable[[str], GeoResult]] | None = None) -> LookupReport:
    """Resolve ``target`` and query every provider concurrently."""
    providers = providers or PROVIDERS
    ip, hostname = resolve_target(target)

    def run(item: tuple[str, Callable[[str], GeoResult]]):
        name, fn = item
        try:
            return name, fn(ip), None
        except (GeoError, http.HttpError) as exc:
            return name, None, str(exc)

    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        outcomes = list(pool.map(run, providers.items()))  # keeps provider order
    results = [r for _, r, _ in outcomes if r is not None]
    errors = {name: err for name, r, err in outcomes if r is None and err}
    if not results:
        detail = "; ".join(f"{k}: {v}" for k, v in errors.items())
        raise GeoError(f"all providers failed ({detail})")
    spread, confidence = _confidence(results)
    return LookupReport(target=target.strip() or ip, ip=ip, hostname=hostname,
                        results=results, errors=errors, spread_km=spread, confidence=confidence)
