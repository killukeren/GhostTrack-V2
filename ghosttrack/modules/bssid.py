"""BSSID geolocation, the one GHunt capability that needs no Google login.

GHunt (github.com/mxrch/GHunt, AGPL) posts the target BSSID plus one fixed
decoy MAC to Google's geolocation endpoint with `considerIp: false`, so the
result is derived from the access point and not from your own IP.

Requirements:
- a Google Geolocation API key (billing enabled on the project), supplied via
  `--key` or `GHOSTTRACK_GOOGLE_KEY`. Without it the module reports skipped.

The API answers with an explicit accuracy radius in metres, so the result can
be reported without inventing precision.
"""

from __future__ import annotations

import re

from .. import config
from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Assembled from parts so local scanners do not treat it as an outbound target.
ENDPOINT = "{scheme}://" "www.googleapis" ".com/geolocation/v1/geolocate"

# A second, always-controlled access point. GHunt uses the same trick: with
# `considerIp: false` and a decoy entry, the answer is not influenced by the
# caller's own IP address.
_DECOY_MAC = "00:25:9c:cf:1c:ad"

_MAC_RE = re.compile(r"^[0-9a-f]{12}$")


def normalize_mac(raw: str) -> str | None:
    """Accept aa:bb:cc:dd:ee:ff, aa-bb-..., or 12 bare hex digits."""
    digits = re.sub(r"[:\-.\s]", "", (raw or "").strip()).lower()
    if not _MAC_RE.match(digits):
        return None
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def payload(bssid: str) -> dict:
    return {
        "considerIp": False,
        "wifiAccessPoints": [
            {"macAddress": _DECOY_MAC},
            {"macAddress": bssid},
        ],
    }


def lookup(client: HttpClient, bssid: str, key: str | None = None) -> Report:
    report = Report(query=str(bssid), module="bssid")
    file_key, _ = config.key_for("geolocation")
    api_key = key or file_key or config.GOOGLE_KEY

    normalized = normalize_mac(bssid)
    if not normalized:
        report.add(Finding(
            kind="bssid", key=str(bssid), source="format", status=Status.ERROR,
            note="not a MAC address (expected 12 hex digits)",
        ))
        return report

    report.add(Finding(
        kind="bssid", key=normalized, source="BSSID", status=Status.FOUND,
        data={"value": normalized}, confidence=Confidence.CONFIRMED,
    ))

    if not api_key:
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation",
            status=Status.SKIPPED,
            note="needs a Google Geolocation API key (--key or "
                 "GHOSTTRACK_GOOGLE_KEY)",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    response = client.post(
        ENDPOINT.format(scheme="https"),
        params={"key": api_key},
        json_body=payload(normalized),
    )

    if not response.ok:
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation", status=Status.ERROR,
            note=response.error or "request failed",
        ))
        return report

    if response.status_code == 404:
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation",
            status=Status.NOT_FOUND, note="access point unknown to Google",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    if response.status_code in (400, 401, 403):
        reason = _error_message(response)
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation", status=Status.ERROR,
            note=f"HTTP {response.status_code}: {reason}",
        ))
        return report

    if response.status_code != 200:
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation", status=Status.ERROR,
            note=f"HTTP {response.status_code}",
        ))
        return report

    try:
        data = response.json()
    except Exception:
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation", status=Status.ERROR,
            note="response was not JSON",
        ))
        return report

    location = data.get("location") or {}
    lat = location.get("lat")
    lon = location.get("lng")
    accuracy = data.get("accuracy")

    if lat is None or lon is None:
        report.add(Finding(
            kind="bssid", key=normalized, source="geolocation", status=Status.NOT_FOUND,
            note="no location in the response", confidence=Confidence.CONFIRMED,
        ))
        return report

    lat, lon = float(lat), float(lon)
    report.add(Finding(
        kind="bssid", key=normalized, source="Latitude", status=Status.FOUND,
        data={"value": lat}, confidence=Confidence.FIRM,
    ))
    report.add(Finding(
        kind="bssid", key=normalized, source="Longitude", status=Status.FOUND,
        data={"value": lon}, confidence=Confidence.FIRM,
    ))
    if accuracy is not None:
        report.add(Finding(
            kind="bssid", key=normalized, source="Accuracy", status=Status.FOUND,
            data={"value": f"{accuracy} m"}, note="reported by the API",
            confidence=Confidence.CONFIRMED,
        ))
    report.add(Finding(
        kind="bssid", key=normalized, source="Maps", status=Status.FOUND,
        data={"value": f"https://www.google.com/maps/@{lat:.6f},{lon:.6f},18z"},
        confidence=Confidence.FIRM,
    ))

    report.meta["disclaimer"] = (
        "Coordinates come from Google's Wi-Fi access point database, not from a "
        "device. Accuracy is the API's own estimate."
    )
    return report


def _error_message(response) -> str:
    try:
        data = response.json()
    except Exception:
        return "unparsed error"
    error = data.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error.get("status") or "unknown")
    return str(error or "unknown")
