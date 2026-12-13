"""Phone number module, backed by libphonenumber.

Answers that are accurate offline:
- whether the number is valid and possible
- number type (mobile / fixed-line / VoIP / toll-free)
- carrier (limited to libphonenumber's own data)
- country and time zones
- E.164 / international / RFC3966 formatting

What it cannot do: give a precise location or identify the owner. Never claim
otherwise.
"""

from __future__ import annotations

import phonenumbers
from phonenumbers import carrier, geocoder, timezone

from ..models import Confidence, Finding, Report, Status

# Common Indonesian operator prefixes. libphonenumber has its own data; this
# only adds friendlier labels.
_ID_PREFIX = {
    "811": "Telkomsel", "812": "Telkomsel", "813": "Telkomsel",
    "821": "Telkomsel", "822": "Telkomsel", "823": "Telkomsel",
    "851": "Telkomsel", "852": "Telkomsel", "853": "Telkomsel",
    "814": "Indosat Ooredoo", "815": "Indosat Ooredoo", "816": "Indosat Ooredoo",
    "855": "Indosat Ooredoo", "856": "Indosat Ooredoo", "857": "Indosat Ooredoo",
    "858": "Indosat Ooredoo",
    "817": "XL Axiata", "818": "XL Axiata", "819": "XL Axiata",
    "859": "XL Axiata", "877": "XL Axiata", "878": "XL Axiata",
    "831": "Axis", "832": "Axis", "833": "Axis", "838": "Axis",
    "895": "Tri (3)", "896": "Tri (3)", "897": "Tri (3)", "898": "Tri (3)",
    "899": "Tri (3)",
    "881": "Smartfren", "882": "Smartfren", "883": "Smartfren",
    "884": "Smartfren", "885": "Smartfren", "886": "Smartfren", "887": "Smartfren",
    "888": "Smartfren", "889": "Smartfren",
}

_TYPE_NAMES = {
    phonenumbers.PhoneNumberType.MOBILE: "mobile",
    phonenumbers.PhoneNumberType.FIXED_LINE: "fixed-line",
    phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE: "fixed-line or mobile",
    phonenumbers.PhoneNumberType.TOLL_FREE: "toll-free",
    phonenumbers.PhoneNumberType.PREMIUM_RATE: "premium-rate",
    phonenumbers.PhoneNumberType.SHARED_COST: "shared-cost",
    phonenumbers.PhoneNumberType.VOIP: "VoIP",
    phonenumbers.PhoneNumberType.PERSONAL_NUMBER: "personal number",
    phonenumbers.PhoneNumberType.PAGER: "pager",
    phonenumbers.PhoneNumberType.UAN: "UAN",
    phonenumbers.PhoneNumberType.VOICEMAIL: "voicemail",
    phonenumbers.PhoneNumberType.UNKNOWN: "unknown",
}

_FIELDS = (
    ("valid", "Valid"),
    ("possible", "Possible"),
    ("type", "Type"),
    ("region", "Region"),
    ("country_code", "Country Code"),
    ("carrier", "Carrier"),
    ("location", "Location (prefix)"),
    ("timezone", "Timezone"),
    ("e164", "E.164"),
    ("international", "International"),
    ("national", "National"),
    ("rfc3966", "RFC3966"),
    ("national_number", "National Number"),
)

_CONFIRMED_FIELDS = {"valid", "possible", "e164"}

# Signals that come straight from libphonenumber's number type, not from a
# reputation database. Each entry: (label, why it matters).
_RISK_BY_TYPE = {
    phonenumbers.PhoneNumberType.VOIP:
        ("voip", "virtual line: obtainable without a physical SIM, often used "
                 "for throwaway registrations"),
    phonenumbers.PhoneNumberType.PREMIUM_RATE:
        ("premium-rate", "calls or messages may be billed at a premium"),
    phonenumbers.PhoneNumberType.SHARED_COST:
        ("shared-cost", "the recipient pays part of the charge"),
    phonenumbers.PhoneNumberType.UNKNOWN:
        ("unknown-type", "the prefix does not map to a known line type"),
}


def _risk_signals(number_type) -> list[tuple[str, str]]:
    """Return the risk labels supported by the number type alone."""
    label = _RISK_BY_TYPE.get(number_type)
    return [label] if label else []


def _parse(number: str, region: str | None):
    """Parse the number, preferring a candidate that is actually valid.

    A number with a leading '+' carries its own country, so no region hint is
    needed. Without '+', a hint is required; when none is given we try a small
    list and keep the first candidate that validates, not merely the first one
    that parses.
    """
    number = number.strip()

    if number.startswith("+"):
        candidates: list[str | None] = [None]
    elif region:
        candidates = [region.upper()]
    else:
        candidates = ["ID", "US", "GB", "SG", "MY"]

    parsed: list[tuple] = []
    last_error = None
    for candidate in candidates:
        try:
            parsed.append((phonenumbers.parse(number, candidate), candidate))
        except phonenumbers.NumberParseException as exc:
            last_error = exc

    if not parsed:
        if last_error:
            raise last_error
        raise phonenumbers.NumberParseException(
            phonenumbers.NumberParseException.NOT_A_NUMBER, number)

    # Valid beats possible beats "it parsed".
    for candidate_number, candidate_region in parsed:
        if phonenumbers.is_valid_number(candidate_number):
            return candidate_number, candidate_region
    for candidate_number, candidate_region in parsed:
        if phonenumbers.is_possible_number(candidate_number):
            return candidate_number, candidate_region
    return parsed[0][0], parsed[0][1]


def _id_operator(parsed) -> str:
    if parsed.country_code != 62:
        return ""
    national = str(parsed.national_number)
    for prefix_len in (3, 4):
        operator = _ID_PREFIX.get(national[:prefix_len])
        if operator:
            return operator
    return ""


def lookup(client, number: str, region: str | None = None) -> Report:
    report = Report(query=number, module="phone")

    try:
        parsed, used_region = _parse(number, region)
    except phonenumbers.NumberParseException as exc:
        report.add(Finding(
            kind="phone", key=number, source="parse", status=Status.ERROR,
            note=f"{exc.error_type.name.lower()}: {exc._msg}",
        ))
        return report

    report.meta["region_used"] = used_region

    # A number without a country code was interpreted using a hint. Say so,
    # because that assumption is the one thing that can be wrong.
    if not number.strip().startswith("+") and not region:
        report.add(Finding(
            kind="phone", key=number, source="assumed region",
            status=Status.FOUND,
            data={"value": used_region or "unknown"},
            note="no country code in the number; pass --region to override",
            confidence=Confidence.TENTATIVE,
        ))

    valid = phonenumbers.is_valid_number(parsed)
    possible = phonenumbers.is_possible_number(parsed)

    if not valid and not possible:
        report.add(Finding(
            kind="phone", key=number, source="validity", status=Status.NOT_FOUND,
            note="number is neither valid nor possible",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    number_type = phonenumbers.number_type(parsed)
    carrier_name = carrier.name_for_number(parsed, "en") or _id_operator(parsed)
    zones = [z for z in timezone.time_zones_for_number(parsed) if z != "Etc/Unknown"]

    values = {
        "valid": valid,
        "possible": possible,
        "type": _TYPE_NAMES.get(number_type, "unknown"),
        "region": phonenumbers.region_code_for_number(parsed) or "",
        "country_code": f"+{parsed.country_code}",
        "carrier": carrier_name,
        "location": geocoder.description_for_number(parsed, "en") or "",
        "timezone": zones,
        "e164": phonenumbers.format_number(
            parsed, phonenumbers.PhoneNumberFormat.E164),
        "international": phonenumbers.format_number(
            parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL),
        "national": phonenumbers.format_number(
            parsed, phonenumbers.PhoneNumberFormat.NATIONAL),
        "rfc3966": phonenumbers.format_number(
            parsed, phonenumbers.PhoneNumberFormat.RFC3966),
        "national_number": str(parsed.national_number),
    }

    for key, label in _FIELDS:
        value = values.get(key)
        if value in (None, "", []):
            continue
        report.add(Finding(
            kind="phone", key=number, source=label, status=Status.FOUND,
            data={"value": value},
            confidence=Confidence.CONFIRMED if key in _CONFIRMED_FIELDS
            else Confidence.FIRM,
        ))

    report.meta["disclaimer"] = (
        "Carrier and location come from the number prefix, not a live lookup. "
        "This does not identify the owner."
    )

    signals = _risk_signals(number_type)
    if signals:
        for label, why in signals:
            report.add(Finding(
                kind="phone", key=number, source=f"Risk: {label}",
                status=Status.FOUND, data={"value": "yes"}, note=why,
                confidence=Confidence.FIRM,
            ))
    else:
        report.add(Finding(
            kind="phone", key=number, source="Risk", status=Status.FOUND,
            data={"value": "no elevated signals"},
            note="type-based only: a normal mobile line can still be spammy",
            confidence=Confidence.TENTATIVE,
        ))

    return report


def lookup_batch(client, numbers: list[str], region: str | None = None) -> list[Report]:
    return [lookup(client, n, region) for n in numbers if n.strip()]
