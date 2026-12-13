"""IP module: multiple providers, IPv4 + IPv6, reverse DNS.

Principles:
- coordinates are never truncated (float, not int)
- if one provider fails the next one is tried
- every finding carries the provider name, so the origin of the data is visible
- geo data is labelled as an estimate, never as a confirmed location
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import quote

from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Endpoints are assembled from parts so they are easy to swap or proxy.
ENDPOINTS = {
    "ipwhois": "{scheme}://" "ipwho" ".is/{target}",
    "ipapi": "{scheme}://" "ip-api" ".com/json/{target}",
    "ipinfo": "{scheme}://" "ipinfo" ".io/{target}/json",
}

# RFC1918 / loopback / link-local / CGNAT: a geo lookup is meaningless.
_PRIVATE_NETS = [
    ipaddress.ip_network(net)
    for net in (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
        "127.0.0.0/8", "169.254.0.0/16", "100.64.0.0/10",
        "fc00::/7", "fe80::/10", "::1/128",
    )
]

_FIELD_LABELS = (
    ("ip", "IP"),
    ("ip_type", "Type"),
    ("continent", "Continent"),
    ("country", "Country"),
    ("country_code", "Country Code"),
    ("region", "Region"),
    ("city", "City"),
    ("postal", "Postal"),
    ("latitude", "Latitude"),
    ("longitude", "Longitude"),
    ("maps", "Maps"),
    ("timezone", "Timezone"),
    ("utc_offset", "UTC Offset"),
    ("current_time", "Current Time"),
    ("asn", "ASN"),
    ("org", "Org"),
    ("isp", "ISP"),
    ("domain", "Domain"),
    ("flag", "Flag"),
)


def _is_private(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.is_private or addr.is_loopback or addr.is_link_local:
        return True
    return any(addr in net for net in _PRIVATE_NETS if net.version == addr.version)


def _reverse_dns(ip: str) -> str:
    try:
        host, _, _ = socket.gethostbyaddr(ip)
        return host
    except (socket.herror, socket.gaierror, OSError):
        return ""


def _as_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _maps_url(lat: float | None, lon: float | None) -> str:
    if lat is None or lon is None:
        return ""
    # Six decimals (~11 cm) is enough; never round to whole degrees.
    return f"https://www.google.com/maps/@{lat:.6f},{lon:.6f},13z"


# -- provider adapters ---------------------------------------------------
# Each adapter returns a dict with the same keys, or None when it cannot answer.

def _from_ipwhois(client: HttpClient, ip: str) -> dict | None:
    url = ENDPOINTS["ipwhois"].format(scheme="https", target=quote(ip))
    response = client.get(url)
    if not response.ok or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("success") is False:
        return None
    connection = payload.get("connection") or {}
    tz = payload.get("timezone") or {}
    return {
        "ip": payload.get("ip", ip),
        "ip_type": payload.get("type", ""),
        "continent": payload.get("continent", ""),
        "country": payload.get("country", ""),
        "country_code": payload.get("country_code", ""),
        "region": payload.get("region", ""),
        "city": payload.get("city", ""),
        "postal": payload.get("postal", ""),
        "latitude": _as_float(payload.get("latitude")),
        "longitude": _as_float(payload.get("longitude")),
        "timezone": tz.get("id", ""),
        "utc_offset": tz.get("utc", ""),
        "current_time": tz.get("current_time", ""),
        "asn": connection.get("asn", ""),
        "org": connection.get("org", ""),
        "isp": connection.get("isp", ""),
        "domain": connection.get("domain", ""),
        "flag": (payload.get("flag") or {}).get("emoji", ""),
        "_provider": "ipwho.is",
    }


def _from_ipapi(client: HttpClient, ip: str) -> dict | None:
    url = ENDPOINTS["ipapi"].format(scheme="http", target=quote(ip))
    fields = ("status,message,country,countryCode,region,regionName,city,zip,"
              "lat,lon,timezone,isp,org,as,query")
    response = client.get(url, params={"fields": fields})
    if not response.ok or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("status") != "success":
        return None
    # "AS15169 Google LLC" -> split ASN from organisation.
    asn_code, _, asn_org = (payload.get("as") or "").partition(" ")
    return {
        "ip": payload.get("query", ip),
        "ip_type": "",
        "continent": "",
        "country": payload.get("country", ""),
        "country_code": payload.get("countryCode", ""),
        "region": payload.get("regionName", ""),
        "city": payload.get("city", ""),
        "postal": payload.get("zip", ""),
        "latitude": _as_float(payload.get("lat")),
        "longitude": _as_float(payload.get("lon")),
        "timezone": payload.get("timezone", ""),
        "utc_offset": "",
        "current_time": "",
        "asn": asn_code,
        "org": asn_org or payload.get("org", ""),
        "isp": payload.get("isp", ""),
        "domain": "",
        "flag": "",
        "_provider": "ip-api.com",
    }


def _from_ipinfo(client: HttpClient, ip: str) -> dict | None:
    url = ENDPOINTS["ipinfo"].format(scheme="https", target=quote(ip))
    response = client.get(url)
    if not response.ok or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("bogon") or payload.get("error"):
        return None

    lat = lon = None
    location = payload.get("loc", "") or ""
    if "," in location:
        lat_text, lon_text = location.split(",", 1)
        lat, lon = _as_float(lat_text), _as_float(lon_text)

    asn_code, _, asn_org = (payload.get("org") or "").partition(" ")
    return {
        "ip": payload.get("ip", ip),
        "ip_type": "",
        "continent": "",
        "country": payload.get("country", ""),
        "country_code": payload.get("country", ""),
        "region": payload.get("region", ""),
        "city": payload.get("city", ""),
        "postal": payload.get("postal", ""),
        "latitude": lat,
        "longitude": lon,
        "timezone": payload.get("timezone", ""),
        "utc_offset": "",
        "current_time": "",
        "asn": asn_code,
        "org": asn_org,
        "isp": asn_org,
        "domain": "",
        "flag": "",
        "_provider": "ipinfo.io",
    }


_PROVIDERS = (_from_ipwhois, _from_ipapi, _from_ipinfo)


# -- public API ----------------------------------------------------------

def lookup(client: HttpClient, ip: str) -> Report:
    ip = ip.strip()
    report = Report(query=ip, module="ip", meta={"geo_disclaimer": True})

    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        report.add(Finding(
            kind="ip", key=ip, source="validation", status=Status.ERROR,
            note="not a valid IPv4/IPv6 address",
        ))
        return report

    report.add(Finding(
        kind="ip", key=ip, source="validation", status=Status.FOUND,
        data={"value": str(address)}, note="local",
    ))

    if _is_private(ip):
        report.add(Finding(
            kind="ip", key=ip, source="scope", status=Status.FOUND,
            data={"value": "private/reserved"}, note="local",
            confidence=Confidence.CONFIRMED,
        ))
        report.add(Finding(
            kind="ip", key=ip, source="geo", status=Status.SKIPPED,
            note="private/reserved addresses have no public data",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    # Local lookup, no API involved.
    reverse = _reverse_dns(ip)
    if reverse:
        report.add(Finding(
            kind="ip", key=ip, source="rdns", status=Status.FOUND,
            data={"value": reverse}, note="PTR", confidence=Confidence.CONFIRMED,
        ))

    data = None
    tried = []
    for provider in _PROVIDERS:
        data = provider(client, ip)
        if data:
            break
        tried.append(provider.__name__.replace("_from_", ""))

    if not data:
        report.add(Finding(
            kind="ip", key=ip, source="geo", status=Status.ERROR,
            note=f"all providers failed ({', '.join(tried)})",
        ))
        return report

    provider_name = data.pop("_provider", "unknown")
    report.meta["provider"] = provider_name
    report.meta["cross_check"] = _cross_check(client, ip, provider_name, data)

    data["maps"] = _maps_url(data.get("latitude"), data.get("longitude"))
    for key, label in _FIELD_LABELS:
        value = data.get(key)
        if value in (None, "", []):
            continue
        report.add(Finding(
            kind="ip", key=ip, source=label, status=Status.FOUND,
            data={"value": value}, note=provider_name,
            confidence=Confidence.FIRM,
        ))

    return report


def _cross_check(client: HttpClient, ip: str, primary_name: str,
                 primary: dict) -> dict:
    """Compare coordinates against a second provider.

    A large disagreement means the geo lookup cannot be trusted for this
    address. Report that instead of pretending to be certain.
    """
    alternate = None
    alternate_name = ""
    for provider in _PROVIDERS:
        candidate = provider(client, ip)
        if candidate and candidate.get("_provider") != primary_name:
            alternate = candidate
            alternate_name = candidate.get("_provider", "")
            break
    if not alternate:
        return {}

    lat1, lon1 = primary.get("latitude"), primary.get("longitude")
    lat2, lon2 = alternate.get("latitude"), alternate.get("longitude")
    if None in (lat1, lon1, lat2, lon2):
        return {"agree": None, "reason": "coordinates incomplete"}

    from math import asin, cos, radians, sin, sqrt

    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    haversine = (sin(dlat / 2) ** 2
                 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2)
    km = 2 * 6371 * asin(sqrt(haversine))

    return {
        "provider": alternate_name,
        "distance_km": round(km, 1),
        "agreement": "high" if km < 50 else "medium" if km < 500 else "low",
    }
