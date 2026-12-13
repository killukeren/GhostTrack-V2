"""Domain module: RDAP, DNS, certificate transparency.

RDAP replaces WHOIS because it runs over HTTPS, works on Windows, and needs
no extra binary.

DNS needs dnspython for records beyond A/AAAA. Without it the module still
runs and reports the reduced coverage honestly (status skipped, no guessing).
"""

from __future__ import annotations

import json
import socket

from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

RDAP_BASE = "{scheme}://" "rdap" ".org/domain/{domain}"
CRTSH = "{scheme}://" "crt" ".sh/?q={domain}&output=json"

_DNS_TYPES = ("A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA")


def _rdap(client: HttpClient, domain: str) -> tuple[dict | None, str, str]:
    url = RDAP_BASE.format(scheme="https", domain=domain)
    response = client.get(url, headers={"Accept": "application/rdap+json"})
    if not response.ok:
        return None, "", "every RDAP server failed"
    if response.status_code == 404:
        return None, "", "domain is not registered"
    try:
        payload = response.json()
    except Exception:
        return None, "", "RDAP response was not JSON"
    if isinstance(payload, dict):
        return payload, url, ""
    return None, "", "unexpected RDAP payload"


def _extract_rdap(payload: dict) -> dict:
    """Pull the useful fields out of an RDAP response, without guessing."""
    out: dict = {}

    for event in payload.get("events") or []:
        action = (event.get("eventAction") or "").lower()
        date = event.get("eventDate") or ""
        if action and date:
            out[f"event:{action}"] = date

    for entity in payload.get("entities") or []:
        roles = [r.lower() for r in (entity.get("roles") or [])]
        if "registrar" not in roles:
            continue
        vcard = entity.get("vcardArray") or []
        if len(vcard) > 1 and isinstance(vcard[1], list):
            for item in vcard[1]:
                if isinstance(item, list) and len(item) >= 4 and item[0] == "fn":
                    out["registrar"] = str(item[3])
                    break
        for child in entity.get("entities") or []:
            child_roles = [r.lower() for r in (child.get("roles") or [])]
            if "abuse" not in child_roles:
                continue
            child_vcard = child.get("vcardArray") or []
            if len(child_vcard) > 1 and isinstance(child_vcard[1], list):
                for item in child_vcard[1]:
                    if isinstance(item, list) and len(item) >= 4 and item[0] == "email":
                        out["abuse_email"] = str(item[3])

    if payload.get("status"):
        out["status"] = payload["status"]

    nameservers = [
        (item.get("ldhName") or item.get("unicodeName") or "").lower()
        for item in (payload.get("nameservers") or [])
    ]
    if nameservers:
        out["nameservers"] = [n for n in nameservers if n]

    secure = payload.get("secureDNS")
    if secure is not None:
        out["dnssec_signed"] = bool(secure.get("delegationSigned"))

    return out


def _dns_records(domain: str) -> tuple[dict, str]:
    """Return (records, note)."""
    try:
        import dns.resolver  # type: ignore
    except ImportError:
        # Minimal fallback: A/AAAA through the resolver only.
        records = {}
        try:
            info = socket.getaddrinfo(domain, None)
            ipv4 = sorted({i[4][0] for i in info if i[0] == socket.AF_INET})
            ipv6 = sorted({i[4][0] for i in info if i[0] == socket.AF_INET6})
            if ipv4:
                records["A"] = ipv4
            if ipv6:
                records["AAAA"] = ipv6
        except socket.gaierror:
            pass
        return records, "dnspython not installed, A/AAAA only"

    records = {}
    for record_type in _DNS_TYPES:
        try:
            answers = dns.resolver.resolve(domain, record_type, lifetime=6)
        except Exception:  # noqa: BLE001 - a missing record type is normal
            continue
        values = []
        for answer in answers:
            if record_type == "MX":
                values.append(f"{answer.preference} "
                              f"{answer.exchange.to_text().rstrip('.')}")
            elif record_type == "SOA":
                values.append(str(answer).split(" ")[0])
            else:
                values.append(answer.to_text().strip('"'))
        if values:
            records[record_type] = sorted(values)
    return records, ""


def _cert_subdomains(client: HttpClient, domain: str) -> list[str]:
    response = client.get(CRTSH.format(scheme="https", domain=domain))
    if not response.ok or response.status_code != 200:
        return []
    try:
        rows = json.loads(response.text)
    except Exception:
        return []
    suffix = "." + domain.lower()
    names = set()
    for row in rows if isinstance(rows, list) else []:
        for line in (row.get("name_value") or "").lower().split("\n"):
            line = line.strip().lstrip("*.")
            if line.endswith(suffix) or line == domain.lower():
                names.add(line)
    return sorted(names)


def lookup(client: HttpClient, domain: str, *, certificates: bool = False) -> Report:
    domain = domain.strip().lower()
    # Accept a full URL and reduce it to the hostname.
    for prefix in ("https://", "http://"):
        if domain.startswith(prefix):
            domain = domain[len(prefix):]
    domain = domain.split("/")[0].split(":")[0].strip(".")

    report = Report(query=domain, module="domain")

    if not domain or "." not in domain:
        report.add(Finding(
            kind="domain", key=domain, source="validation", status=Status.ERROR,
            note="not a valid domain name",
        ))
        return report

    payload, source_url, note = _rdap(client, domain)
    if payload:
        for key, value in _extract_rdap(payload).items():
            report.add(Finding(
                kind="domain", key=domain, source=key, status=Status.FOUND,
                data={"value": value}, note="RDAP",
                confidence=Confidence.CONFIRMED,
            ))
        report.meta["rdap_url"] = source_url
    else:
        report.add(Finding(
            kind="domain", key=domain, source="RDAP",
            status=Status.NOT_FOUND if "not registered" in note else Status.ERROR,
            note=note,
        ))

    records, dns_note = _dns_records(domain)
    for record_type, values in records.items():
        report.add(Finding(
            kind="domain", key=domain, source=f"DNS {record_type}",
            status=Status.FOUND, data={"value": values},
            confidence=Confidence.CONFIRMED,
        ))
    if dns_note:
        report.add(Finding(
            kind="domain", key=domain, source="DNS", status=Status.SKIPPED,
            note=dns_note,
        ))
    elif not records:
        report.add(Finding(
            kind="domain", key=domain, source="DNS", status=Status.NOT_FOUND,
            note="no readable A/AAAA/MX/NS record",
        ))

    if certificates:
        subdomains = _cert_subdomains(client, domain)
        if subdomains:
            report.add(Finding(
                kind="domain", key=domain, source="ct.sh subdomains",
                status=Status.FOUND, data={"value": subdomains},
                note=f"{len(subdomains)} names", confidence=Confidence.FIRM,
            ))
        else:
            report.add(Finding(
                kind="domain", key=domain, source="ct.sh subdomains",
                status=Status.UNKNOWN, note="no results, or the source did not respond",
            ))

    return report
