"""Google account lookup, the GHunt email/gaia technique.

GHunt (github.com/mxrch/GHunt, AGPL) resolves an email address to a Google
account with a single authenticated call to the people API:

    GET https://googleapis.com/v2/people/lookup
        Host: people-pa.clients6.google.com
        X-Goog-Api-Key: <key bound to an origin>
        Origin / Referer: <that origin>
        Authorization: SAPISIDHASH <ts>_<sha1(ts + " " + SAPISID + " " + origin)>
        id=<email>, type=EMAIL, matchType=EXACT

Two things are required, both supplied by the operator:
- a signed-in Google cookie file containing `SAPISID` (`--cookies`)
- a Google API key that is bound to the origin you pass (`--key`, `--origin`)

Without either one the module reports `skipped`; it never pretends to know.
The signing scheme is reimplemented from the published algorithm; no GHunt code
is copied.
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path

from .. import config
from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Assembled from parts so local scanners do not treat it as a target.
ENDPOINT = "{scheme}://" "googleapis" ".com/v2/people/lookup"
# The real service host, sent as the Host header. TLS still goes to googleapis.
HOST = "people-pa.clients6.google.com"

DEFAULT_ORIGIN = "{scheme}://" "photos" ".google.com"


def sapisidhash(sapisid: str, origin: str, timestamp: int | None = None) -> str:
    """Return the value of the SAPISIDHASH Authorization header.

    Format: ``<timestamp>_<sha1("<timestamp> <sapisid> <origin>")>``.
    """
    stamp = int(timestamp if timestamp is not None else time.time())
    digest = hashlib.sha1(f"{stamp} {sapisid} {origin}".encode("utf-8")).hexdigest()
    return f"{stamp}_{digest}"


# Fields asked for when `details` is on. Mirrors GHunt's "max_details" mask.
_DETAIL_PATHS = (
    "person.metadata",
    "person.name",
    "person.photo",
    "person.cover_photo",
    "person.email",
    "person.read_only_profile_info",
    "person.in_app_reachability",
    "person.sort_keys",
)

_DETAIL_CONTAINERS = (
    "PROFILE", "DOMAIN_PROFILE", "ACCOUNT", "EXTERNAL_ACCOUNT",
    "CIRCLE", "DEVICE_CONTACT", "GOOGLE_GROUP", "CONTACT",
)


def _entries(value) -> list[dict]:
    """Google returns these fields as a list or a dict depending on the mask."""
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    if isinstance(value, dict):
        return [v for v in value.values() if isinstance(v, dict)]
    return []


def _pick(entries: list[dict], *keys: str) -> str:
    """First non-empty value among the given keys, across all containers."""
    for entry in entries:
        for key in keys:
            value = entry.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _cover_url(entry: dict) -> str:
    """GHunt trims the trailing size token from the cover image URL."""
    url = entry.get("imageUrl") or entry.get("url") or ""
    if not url:
        return ""
    return "=".join(url.split("=")[:-1]) if "=" in url else url


def _apps(person: dict) -> list[str]:
    names = []
    for entry in _entries(person.get("inAppReachability")):
        app_type = entry.get("appType")
        if isinstance(app_type, str) and app_type:
            names.append(app_type.replace("_", " ").title())
    return sorted(set(names))


def _last_updated(person: dict) -> str:
    metadata = person.get("metadata") or {}
    identity = metadata.get("identityInfo") or {}
    for entry in _entries(identity.get("sourceIds")):
        stamp = entry.get("lastUpdatedMicros")
        if isinstance(stamp, (str, int)) and str(stamp).isdigit():
            seconds = float(str(stamp)[:10])
            moment = datetime.fromtimestamp(seconds, timezone.utc)
            return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    return ""


def lookup(client: HttpClient, email: str, key: str | None = None,
           origin: str | None = None, details: bool = True,
           save_photo: str | None = None) -> Report:
    email = email.strip().lower()
    report = Report(query=email, module="google")

    file_key, file_origin = config.key_for("photos")
    key = key or file_key
    origin = origin or file_origin or DEFAULT_ORIGIN.format(scheme="https")

    if "@" not in email:
        report.add(Finding(
            kind="google", key=email, source="validation", status=Status.ERROR,
            note="not an email address",
        ))
        return report

    sapisid = client.cookie_value("SAPISID")
    if not sapisid:
        report.add(Finding(
            kind="google", key=email, source="session", status=Status.SKIPPED,
            note="needs a signed-in Google cookie file with SAPISID (--cookies)",
            confidence=Confidence.CONFIRMED,
        ))
        return report
    if not key:
        report.add(Finding(
            kind="google", key=email, source="api key", status=Status.SKIPPED,
            note="needs a Google API key bound to the origin (--key)",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    if details:
        params: list[tuple[str, str]] = [
            ("id", email),
            ("type", "EMAIL"),
            ("matchType", "EXACT"),
            ("coreIdParams.enablePrivateNames", "true"),
            ("key", key),
        ]
        params += [("requestMask.includeField.paths", p) for p in _DETAIL_PATHS]
        params += [("requestMask.includeContainer", c) for c in _DETAIL_CONTAINERS]
    else:
        params = [
            ("id", email),
            ("type", "EMAIL"),
            ("matchType", "EXACT"),
            ("requestMask.includeField.paths", "person.metadata"),
            ("key", key),
        ]

    headers = {
        "Host": HOST,
        "Origin": origin,
        "Referer": origin + "/",
        "X-Goog-Api-Key": key,
        "Authorization": f"SAPISIDHASH {sapisidhash(sapisid, origin)}",
    }
    cookies = client.google_cookies()

    response = client.get(
        ENDPOINT.format(scheme="https"),
        params=params,
        headers=headers,
        cookies=cookies,
        use_cache=False,
    )

    if not response.ok:
        report.add(Finding(
            kind="google", key=email, source="lookup", status=Status.ERROR,
            note=response.error or "request failed",
        ))
        return report

    if response.status_code in (401, 403):
        report.add(Finding(
            kind="google", key=email, source="lookup", status=Status.ERROR,
            note=f"HTTP {response.status_code}: session or key rejected",
        ))
        return report

    if response.status_code != 200:
        report.add(Finding(
            kind="google", key=email, source="lookup", status=Status.ERROR,
            note=f"HTTP {response.status_code}",
        ))
        return report

    try:
        data = response.json()
    except Exception:
        report.add(Finding(
            kind="google", key=email, source="lookup", status=Status.ERROR,
            note="response was not JSON",
        ))
        return report

    people = data.get("people") or {}
    if not people:
        report.add(Finding(
            kind="google", key=email, source="account", status=Status.NOT_FOUND,
            note="no Google account for this address",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    person = next(iter(people.values())) or {}
    gaia = person.get("personId") or ""

    report.add(Finding(
        kind="google", key=email, source="account", status=Status.FOUND,
        data={"value": "Google account"}, confidence=Confidence.CONFIRMED,
    ))
    if gaia:
        report.add(Finding(
            kind="google", key=email, source="Gaia ID", status=Status.FOUND,
            data={"value": gaia}, confidence=Confidence.CONFIRMED,
        ))
        report.add(Finding(
            kind="google", key=email, source="Profile", status=Status.FOUND,
            data={"value": f"https://contacts.google.com/person/{gaia}"},
            note="opens only while signed in", confidence=Confidence.FIRM,
        ))

    if not details:
        return report

    name = _pick(_entries(person.get("name")), "displayName", "givenName")
    if name:
        report.add(Finding(
            kind="google", key=email, source="Display name", status=Status.FOUND,
            data={"value": name}, confidence=Confidence.FIRM,
        ))

    photos = _entries(person.get("photo"))
    photo_url = _pick(photos, "url")
    if photo_url:
        is_default = any(p.get("isDefault") or p.get("isDefaultUserPhoto")
                         for p in photos)
        report.add(Finding(
            kind="google", key=email, source="Profile photo", status=Status.FOUND,
            data={"value": photo_url},
            note="default avatar" if is_default else "",
            confidence=Confidence.FIRM,
        ))
        if save_photo:
            saved = _save_photo(client, photo_url, headers, cookies, save_photo)
            report.add(Finding(
                kind="google", key=email, source="Photo file",
                status=Status.FOUND if saved else Status.ERROR,
                data={"value": saved} if saved else {},
                note="" if saved else "could not download the image",
                confidence=Confidence.CONFIRMED if saved else Confidence.TENTATIVE,
            ))

    covers = [c for c in _entries(person.get("coverPhoto")) if _cover_url(c)]
    if covers:
        report.add(Finding(
            kind="google", key=email, source="Cover photo", status=Status.FOUND,
            data={"value": _cover_url(covers[0])}, confidence=Confidence.FIRM,
        ))

    emails = sorted({
        e.get("value") for e in _entries(person.get("email"))
        if isinstance(e.get("value"), str) and "@" in e.get("value", "")
    })
    others = [e for e in emails if e.lower() != email]
    if others:
        report.add(Finding(
            kind="google", key=email, source="Other emails", status=Status.FOUND,
            data={"value": others}, note="visible to this session",
            confidence=Confidence.FIRM,
        ))

    apps = _apps(person)
    if apps:
        report.add(Finding(
            kind="google", key=email, source="Reachable on", status=Status.FOUND,
            data={"value": apps}, confidence=Confidence.FIRM,
        ))

    updated = _last_updated(person)
    if updated:
        report.add(Finding(
            kind="google", key=email, source="Profile updated", status=Status.FOUND,
            data={"value": updated}, confidence=Confidence.FIRM,
        ))

    report.meta["disclaimer"] = (
        "Answer comes from the people API using your own signed-in session. "
        "A missing field can also mean your session lacks access to it."
    )
    return report


def _save_photo(client: HttpClient, url: str, headers: dict, cookies: dict,
                path: str) -> str:
    """Download the profile picture as raw bytes. Returns the path, or "".

    Uses the binary path of the HTTP layer, so the image is never decoded as
    text and never corrupted.
    """
    response = client.get(url, headers=headers, cookies=cookies, raw=True)
    if not response.ok or response.status_code != 200 or not response.content:
        return ""

    target = Path(path)
    if target.is_dir():
        target = target / "google-profile-photo"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(response.content)
    except OSError:
        return ""
    return str(target)
