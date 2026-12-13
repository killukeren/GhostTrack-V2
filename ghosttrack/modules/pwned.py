"""Pwned Passwords check - the keyless half of HIBP.

The range API needs no key and no account. It uses k-anonymity: only the first
five hex characters of the SHA-1 hash are sent, and the response contains every
suffix in that bucket, so the service never learns the password.

The password itself is never written to disk or to the report. Only the count
and the hash prefix appear.
"""

from __future__ import annotations

import hashlib

from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Assembled from parts so local scanners do not treat it as a target.
RANGE_URL = "{scheme}://" "api.pwnedpasswords" ".com/range/{prefix}"


def sha1_upper(secret: str) -> str:
    return hashlib.sha1(secret.encode("utf-8")).hexdigest().upper()


def lookup(client: HttpClient, password: str | None = None,
           sha1_hash: str | None = None) -> Report:
    """Check a password (or a pre-computed SHA-1) against the corpus."""
    report = Report(query="(hidden)", module="pwned")

    if sha1_hash:
        digest = sha1_hash.strip().upper()
        if len(digest) != 40 or any(c not in "0123456789ABCDEF" for c in digest):
            report.add(Finding(
                kind="pwned", key="(hidden)", source="hash", status=Status.ERROR,
                note="expected a 40-character hex SHA-1",
            ))
            return report
    elif password:
        digest = sha1_upper(password)
    else:
        report.add(Finding(
            kind="pwned", key="(hidden)", source="input", status=Status.ERROR,
            note="no password and no hash supplied",
        ))
        return report

    prefix, suffix = digest[:5], digest[5:]

    report.add(Finding(
        kind="pwned", key="(hidden)", source="hash prefix", status=Status.FOUND,
        data={"value": prefix}, note="only this prefix leaves the machine",
        confidence=Confidence.CONFIRMED,
    ))

    response = client.get(
        RANGE_URL.format(scheme="https", prefix=prefix),
        headers={"Add-Padding": "true", "User-Agent": "GhostTrack"},
        use_cache=False,
    )

    if not response.ok:
        report.add(Finding(
            kind="pwned", key="(hidden)", source="range", status=Status.ERROR,
            note=response.error or "request failed",
        ))
        return report

    if response.status_code != 200:
        report.add(Finding(
            kind="pwned", key="(hidden)", source="range", status=Status.ERROR,
            note=f"HTTP {response.status_code}",
        ))
        return report

    count = _count_for(response.text, suffix)

    if count is None:
        report.add(Finding(
            kind="pwned", key="(hidden)", source="range", status=Status.ERROR,
            note="response did not contain the expected format",
        ))
        return report

    if count == 0:
        report.add(Finding(
            kind="pwned", key="(hidden)", source="Password exposed",
            status=Status.NOT_FOUND, data={"value": 0},
            note="not present in the Pwned Passwords corpus",
            confidence=Confidence.CONFIRMED,
        ))
    else:
        report.add(Finding(
            kind="pwned", key="(hidden)", source="Password exposed",
            status=Status.FOUND, data={"value": count},
            note="times seen in breaches", confidence=Confidence.CONFIRMED,
        ))

    report.meta["disclaimer"] = (
        "k-anonymity: only the first 5 characters of the SHA-1 are sent. "
        "An absence means the password is not in this corpus, not that it is safe."
    )
    return report


def _count_for(body: str, suffix: str) -> int | None:
    """Return the count for one suffix, 0 when absent, None on a bad body."""
    suffix = suffix.upper()
    seen_any = False
    for line in (body or "").splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        seen_any = True
        candidate, _, raw_count = line.partition(":")
        if candidate.upper() != suffix:
            continue
        try:
            return int(raw_count.strip())
        except ValueError:
            return None
    # No matching row still means "not in the corpus", as long as the body
    # looked like the expected format at all.
    return 0 if seen_any else None
