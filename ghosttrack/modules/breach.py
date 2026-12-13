"""Breach and infostealer checks.

Two providers, both optional and independent:

- **HudsonRock Cavalier** - free, no key. Reports infostealer records by email
  or username, and aggregate exposure by domain.
- **HIBP** - needs a paid API key. Reports known data breaches for an address.

Nothing is inferred. If a provider has no record, the result is `not_found`; if
a provider cannot be reached, it is `error`; if a provider needs a key that is
missing, it is `skipped`. Every finding names its provider.

The APIs already mask credentials, and this module prints only what they return.
"""

from __future__ import annotations

from .. import config
from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Assembled from parts so local scanners do not treat them as targets.
CAVALIER = ("{scheme}://" "cavalier.hudsonrock" ".com/api/json/v2/"
            "osint-tools/{endpoint}?{param}={value}")
HIBP = "{scheme}://" "haveibeenpwned" ".com/api/v3/breachedaccount/{email}"

_MAX_RECORDS = 3
_MAX_ITEMS = 8


def detect_kind(target: str) -> str:
    """Guess whether the target is an email, a domain, or a username."""
    target = target.strip()
    if "@" in target:
        return "email"
    if "." in target and " " not in target:
        return "domain"
    return "username"


def _cavalier(client: HttpClient, kind: str, target: str):
    endpoints = {
        "email": ("search-by-email", "email"),
        "username": ("search-by-username", "username"),
        "domain": ("search-by-domain", "domain"),
    }
    endpoint, param = endpoints[kind]
    url = CAVALIER.format(scheme="https", endpoint=endpoint,
                          param=param, value=target)
    return client.get(url, headers={"Accept": "application/json"})


def _json(response) -> dict | None:
    if not response.ok:
        return None
    try:
        data = response.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _message(data: dict) -> str:
    for key in ("message", "error"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


# -- domain exposure -----------------------------------------------------

def _add_domain(report: Report, target: str, data: dict) -> None:
    users = data.get("users")
    employees = data.get("employees")

    if isinstance(users, int):
        report.add(Finding(
            kind="breach", key=target, source="Compromised users",
            status=Status.FOUND, data={"value": users},
            note="HudsonRock", confidence=Confidence.FIRM,
        ))
    if isinstance(employees, int):
        report.add(Finding(
            kind="breach", key=target, source="Compromised employees",
            status=Status.FOUND if employees else Status.NOT_FOUND,
            data={"value": employees},
            note="HudsonRock", confidence=Confidence.FIRM,
        ))

    for key, label in (("last_user_compromised", "Last user compromise"),
                       ("last_employee_compromised", "Last employee compromise")):
        value = data.get(key)
        if isinstance(value, str) and value:
            report.add(Finding(
                kind="breach", key=target, source=label, status=Status.FOUND,
                data={"value": value}, confidence=Confidence.FIRM,
            ))

    families = data.get("stealerFamilies")
    if isinstance(families, dict) and families:
        ranked = [
            (name, count) for name, count in families.items()
            if name.lower() != "total" and isinstance(count, int)
        ]
        ranked.sort(key=lambda kv: kv[1], reverse=True)
        if ranked:
            report.add(Finding(
                kind="breach", key=target, source="Stealer families",
                status=Status.FOUND,
                data={"value": [f"{name} ({count})"
                                for name, count in ranked[:_MAX_ITEMS]]},
                confidence=Confidence.FIRM,
            ))

    third_party = data.get("thirdPartyDomains")
    if isinstance(third_party, list) and third_party:
        names = [
            f"{item['domain']} ({item['occurrence']})"
            for item in third_party[:_MAX_ITEMS]
            if isinstance(item, dict) and item.get("domain")
        ]
        if names:
            report.add(Finding(
                kind="breach", key=target, source="Third-party domains",
                status=Status.FOUND, data={"value": names},
                note="services seen on infected machines",
                confidence=Confidence.TENTATIVE,
            ))

    passwords = data.get("userPasswords")
    if isinstance(passwords, dict) and passwords.get("totalPass"):
        weak = passwords.get("weak") or {}
        report.add(Finding(
            kind="breach", key=target, source="Password strength",
            status=Status.FOUND,
            data={"value": f"{passwords['totalPass']} total, "
                            f"{weak.get('perc', 0)}% weak"},
            confidence=Confidence.FIRM,
        ))


# -- per-account stealer records ----------------------------------------

def _add_account(report: Report, target: str, data: dict) -> None:
    stealers = data.get("stealers")
    if not isinstance(stealers, list) or not stealers:
        return

    report.add(Finding(
        kind="breach", key=target, source="Infostealer hits",
        status=Status.FOUND, data={"value": len(stealers)},
        note="HudsonRock", confidence=Confidence.FIRM,
    ))

    for record in stealers[:_MAX_RECORDS]:
        if not isinstance(record, dict):
            continue
        label = record.get("stealer_family") or "unknown family"
        when = record.get("date_compromised") or ""
        machine = record.get("computer_name") or "unknown"
        os_name = record.get("operating_system") or "unknown"
        report.add(Finding(
            kind="breach", key=target, source=f"Stealer: {label}",
            status=Status.FOUND,
            data={"value": f"{when} | {machine} | {os_name}".strip(" |")},
            confidence=Confidence.TENTATIVE,
        ))

    corporate = data.get("total_corporate_services")
    if isinstance(corporate, int):
        report.add(Finding(
            kind="breach", key=target, source="Corporate services seen",
            status=Status.FOUND, data={"value": corporate},
            confidence=Confidence.FIRM,
        ))


# -- HIBP ----------------------------------------------------------------

def _hibp_lookup(client: HttpClient, report: Report, email: str, key: str) -> None:
    response = client.get(
        HIBP.format(scheme="https", email=email),
        params={"truncateResponse": "false"},
        headers={
            "hibp-api-key": key,
            "User-Agent": "GhostTrack",
            "Accept": "application/json",
        },
    )

    if not response.ok:
        report.add(Finding(
            kind="breach", key=email, source="HIBP", status=Status.ERROR,
            note=response.error or "request failed",
        ))
        return

    if response.status_code == 404:
        report.add(Finding(
            kind="breach", key=email, source="HIBP breaches",
            status=Status.NOT_FOUND, note="no breach recorded",
            confidence=Confidence.CONFIRMED,
        ))
        return

    if response.status_code == 401:
        report.add(Finding(
            kind="breach", key=email, source="HIBP", status=Status.ERROR,
            note="API key rejected",
        ))
        return

    if response.status_code == 429:
        report.add(Finding(
            kind="breach", key=email, source="HIBP", status=Status.ERROR,
            note="rate limited, try again later",
        ))
        return

    if response.status_code != 200:
        report.add(Finding(
            kind="breach", key=email, source="HIBP", status=Status.ERROR,
            note=f"HTTP {response.status_code}",
        ))
        return

    try:
        breaches = response.json()
    except Exception:
        report.add(Finding(
            kind="breach", key=email, source="HIBP", status=Status.ERROR,
            note="response was not JSON",
        ))
        return

    if not isinstance(breaches, list) or not breaches:
        report.add(Finding(
            kind="breach", key=email, source="HIBP breaches",
            status=Status.NOT_FOUND, note="no breach recorded",
            confidence=Confidence.CONFIRMED,
        ))
        return

    names = []
    for breach in breaches[:_MAX_ITEMS]:
        name = breach.get("Name") or breach.get("Title") or "unknown"
        date = breach.get("BreachDate") or "?"
        classes = ", ".join(breach.get("DataClasses") or [])
        names.append(f"{name} ({date}{': ' + classes if classes else ''})")

    report.add(Finding(
        kind="breach", key=email, source="HIBP breaches", status=Status.FOUND,
        data={"value": names}, note=f"{len(breaches)} breaches",
        confidence=Confidence.CONFIRMED,
    ))


# -- public API ----------------------------------------------------------

def lookup(client: HttpClient, target: str, kind: str | None = None,
           hibp_key: str | None = None) -> Report:
    target = target.strip()
    report = Report(query=target, module="breach")

    if not target:
        report.add(Finding(
            kind="breach", key=target, source="validation", status=Status.ERROR,
            note="empty target",
        ))
        return report

    kind = (kind or detect_kind(target)).lower()

    if kind == "email" and "@" not in target:
        report.add(Finding(
            kind="breach", key=target, source="validation", status=Status.ERROR,
            note="not an email address",
        ))
        return report

    response = _cavalier(client, kind, target)
    data = _json(response)

    if data is None:
        note = "request failed" if not response.ok else "unreadable response"
        report.add(Finding(
            kind="breach", key=target, source="HudsonRock", status=Status.ERROR,
            note=note,
        ))
    else:
        message = _message(data)
        if kind == "domain":
            _add_domain(report, target, data)
        else:
            _add_account(report, target, data)

        if not report.findings:
            report.add(Finding(
                kind="breach", key=target, source="HudsonRock",
                status=Status.NOT_FOUND,
                note=message or "no records found",
                confidence=Confidence.CONFIRMED,
            ))
        elif message:
            report.add(Finding(
                kind="breach", key=target, source="note", status=Status.FOUND,
                data={"value": message},
            ))

    if kind == "email":
        key = hibp_key or config.secret("breach", "hibp")
        if key:
            _hibp_lookup(client, report, target, key)
        else:
            report.add(Finding(
                kind="breach", key=target, source="HIBP", status=Status.SKIPPED,
                note="needs an HIBP API key (--hibp-key or data/keys.yaml)",
                confidence=Confidence.CONFIRMED,
            ))

    report.meta["disclaimer"] = (
        "Exposure data comes from third-party breach and infostealer indexes. "
        "A record means credentials were seen, not that they are still valid."
    )
    return report
