"""Email module.

What it does, and can defend:
- syntax validation
- disposable / temporary domain detection
- role-based account detection (admin@, info@, ...)
- whether the domain has MX records (can receive mail)
- whether the address has a Gravatar

What it does not do: guess whether the address is "registered on 120 sites".
That needs a login probe per site and produces frequent false positives.
Per-site rules can be added later as a separate module.
"""

from __future__ import annotations

import hashlib
import re

from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}$"
)

# Common disposable domains. Not complete, and never claimed to be.
_DISPOSABLE = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com",
    "throwawaymail.com", "yopmail.com", "sharklasers.com", "getnada.com",
    "trashmail.com", "dispostable.com", "fakeinbox.com", "mailnesia.com",
    "temp-mail.org", "emailondeck.com", "mytemp.email", "moakt.com",
    "spamgourmet.com", "maildrop.cc", "inboxkitten.com", "tempr.email",
}

_ROLE_PREFIXES = {
    "admin", "administrator", "info", "support", "sales", "contact",
    "hello", "help", "billing", "accounts", "hr", "jobs", "careers",
    "security", "abuse", "postmaster", "webmaster", "noreply", "no-reply",
    "marketing", "press", "legal", "privacy", "office", "team",
}


def _mx_lookup(domain: str) -> tuple[bool, list[str], str]:
    """Return (lookup_completed, records, note)."""
    try:
        import dns.resolver  # type: ignore
    except ImportError:
        return False, [], "dnspython not installed (pip install ghosttrack[dns])"
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=6)
        return True, sorted(
            f"{r.preference} {r.exchange.to_text().rstrip('.')}" for r in answers
        ), ""
    except dns.resolver.NoAnswer:
        return True, [], "domain has no MX record"
    except dns.resolver.NXDOMAIN:
        return True, [], "domain does not exist"
    except Exception as exc:  # noqa: BLE001
        return False, [], f"lookup failed: {type(exc).__name__}"


def _gravatar(client: HttpClient, email: str) -> tuple[str, str]:
    digest = hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()
    url = "https://" "gravatar" ".com/avatar/" f"{digest}?d=404&s=1"
    response = client.get(url, allow_redirects=True)
    if not response.ok:
        return Status.ERROR, response.error or "request failed"
    if response.status_code == 200:
        return Status.FOUND, "active Gravatar profile"
    return Status.NOT_FOUND, f"HTTP {response.status_code}"


def lookup(client: HttpClient, email: str, *, check_gravatar: bool = True) -> Report:
    email = email.strip()
    report = Report(query=email, module="email")

    if not _EMAIL_RE.match(email):
        report.add(Finding(
            kind="email", key=email, source="syntax", status=Status.ERROR,
            note="invalid email format",
        ))
        return report

    local, _, domain = email.rpartition("@")
    local_lower = local.lower()
    domain_lower = domain.lower()

    report.add(Finding(
        kind="email", key=email, source="syntax", status=Status.FOUND,
        data={"value": "valid"}, confidence=Confidence.CONFIRMED,
    ))
    report.add(Finding(
        kind="email", key=email, source="local part", status=Status.FOUND,
        data={"value": local}, confidence=Confidence.CONFIRMED,
    ))
    report.add(Finding(
        kind="email", key=email, source="domain", status=Status.FOUND,
        data={"value": domain_lower}, confidence=Confidence.CONFIRMED,
    ))

    if domain_lower in _DISPOSABLE:
        report.add(Finding(
            kind="email", key=email, source="disposable", status=Status.FOUND,
            data={"value": "yes"}, confidence=Confidence.CONFIRMED,
            note="single-use email domain",
        ))
    else:
        report.add(Finding(
            kind="email", key=email, source="disposable", status=Status.FOUND,
            data={"value": "not detected"}, confidence=Confidence.TENTATIVE,
            note="local list, not exhaustive",
        ))

    if local_lower in _ROLE_PREFIXES or local_lower.split("+")[0] in _ROLE_PREFIXES:
        report.add(Finding(
            kind="email", key=email, source="account type", status=Status.FOUND,
            data={"value": "role-based / shared mailbox"},
            confidence=Confidence.FIRM,
        ))

    if "+" in local:
        report.add(Finding(
            kind="email", key=email, source="plus-tag", status=Status.FOUND,
            data={"value": local.split("+", 1)[0]},
            note="base address behind plus-addressing",
            confidence=Confidence.CONFIRMED,
        ))

    resolved, records, note = _mx_lookup(domain_lower)
    if records:
        report.add(Finding(
            kind="email", key=email, source="MX", status=Status.FOUND,
            data={"value": records}, confidence=Confidence.CONFIRMED,
        ))
    elif resolved:
        report.add(Finding(
            kind="email", key=email, source="MX", status=Status.NOT_FOUND,
            note=note, confidence=Confidence.CONFIRMED,
        ))
    else:
        report.add(Finding(
            kind="email", key=email, source="MX", status=Status.SKIPPED, note=note,
        ))

    if check_gravatar:
        status, note = _gravatar(client, email)
        report.add(Finding(
            kind="email", key=email, source="Gravatar", status=status,
            note=note, confidence=Confidence.FIRM,
        ))

    report.meta["disclaimer"] = (
        "MX and Gravatar confirm infrastructure and a public profile only, "
        "not that the owner reads this mailbox."
    )
    return report
