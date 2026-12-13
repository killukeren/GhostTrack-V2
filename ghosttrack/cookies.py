"""Inspect a Netscape cookie file before using it.

The Google modules need `SAPISID`. Cookie values are secrets, so this module
only reports which names exist and how many, never the values themselves.
"""

from __future__ import annotations

from http.cookiejar import LoadError, MozillaCookieJar
from pathlib import Path

from .models import Confidence, Finding, Report, Status

# Cookies that a working Google web session usually carries.
_GOOGLE_EXPECTED = ("SAPISID", "__Secure-3PAPISID", "SID", "HSID", "SSID")


def inspect(path: str) -> Report:
    report = Report(query=str(path), module="cookies")
    target = Path(path)

    if not target.exists():
        report.add(Finding(
            kind="cookies", key=str(path), source="file", status=Status.ERROR,
            note="file not found",
        ))
        return report

    try:
        jar = MozillaCookieJar(str(target))
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, LoadError) as exc:
        report.add(Finding(
            kind="cookies", key=str(path), source="format", status=Status.ERROR,
            note=f"not a Netscape cookie file ({type(exc).__name__})",
        ))
        return report

    cookies = list(jar)
    domains = sorted({(c.domain or "").lstrip(".").lower() for c in cookies if c.domain})
    names = {c.name for c in cookies}

    report.add(Finding(
        kind="cookies", key=str(path), source="cookies", status=Status.FOUND,
        data={"value": len(cookies)}, confidence=Confidence.CONFIRMED,
    ))
    report.add(Finding(
        kind="cookies", key=str(path), source="domains", status=Status.FOUND,
        data={"value": domains}, confidence=Confidence.CONFIRMED,
    ))

    google_names = sorted(n for n in names if n in _GOOGLE_EXPECTED)
    if google_names:
        report.add(Finding(
            kind="cookies", key=str(path), source="google cookies", status=Status.FOUND,
            data={"value": google_names}, confidence=Confidence.CONFIRMED,
        ))

    sapisid = "SAPISID" in names
    report.add(Finding(
        kind="cookies", key=str(path), source="SAPISID",
        status=Status.FOUND if sapisid else Status.NOT_FOUND,
        data={"value": "present" if sapisid else "absent"},
        note="required by the google module" if not sapisid else "",
        confidence=Confidence.CONFIRMED,
    ))

    if any("google.com" in d for d in domains) and not sapisid:
        report.add(Finding(
            kind="cookies", key=str(path), source="note", status=Status.FOUND,
            data={"value": "Google cookies found without SAPISID"},
            note="export again while signed in, from a google.com tab",
            confidence=Confidence.FIRM,
        ))

    report.meta["disclaimer"] = (
        "Values are never printed. A cookie file is a live credential: treat it "
        "like a password and do not commit it."
    )
    return report
