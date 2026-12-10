"""Phone number information (carrier, region, timezone, format)."""
from __future__ import annotations

import argparse

import phonenumbers
from phonenumbers import PhoneNumberFormat, PhoneNumberType, carrier, geocoder, timezone

from ghosttrack.core import ui
from ghosttrack.core.config import DEFAULT_REGION

NAME = "phone"
TITLE = "Phone Number Tracker"
HELP = "show public information about a phone number"

_TYPES = {
    PhoneNumberType.MOBILE: "Mobile number",
    PhoneNumberType.FIXED_LINE: "Fixed-line number",
    PhoneNumberType.FIXED_LINE_OR_MOBILE: "Fixed-line or mobile number",
    PhoneNumberType.TOLL_FREE: "Toll-free number",
    PhoneNumberType.VOIP: "VoIP number",
}


class PhoneError(Exception):
    pass


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("number", help="phone number, e.g. +6281xxxxxxxxx")
    parser.add_argument("--region", default=DEFAULT_REGION,
                        help=f"default region for numbers without +code (default {DEFAULT_REGION})")


def analyze(number: str, region: str = DEFAULT_REGION) -> dict:
    try:
        parsed = phonenumbers.parse(number, region)
    except phonenumbers.NumberParseException as exc:
        raise PhoneError(f"cannot parse number: {exc}") from exc
    return {
        "location": geocoder.description_for_number(parsed, "id"),
        "region_code": phonenumbers.region_code_for_number(parsed),
        "timezone": ", ".join(timezone.time_zones_for_number(parsed)),
        "operator": carrier.name_for_number(parsed, "en"),
        "valid": phonenumbers.is_valid_number(parsed),
        "possible": phonenumbers.is_possible_number(parsed),
        "international": phonenumbers.format_number(parsed, PhoneNumberFormat.INTERNATIONAL),
        "mobile_dial": phonenumbers.format_number_for_mobile_dialing(parsed, region, with_formatting=True),
        "e164": phonenumbers.format_number(parsed, PhoneNumberFormat.E164),
        "country_code": parsed.country_code,
        "national_number": parsed.national_number,
        "type": _TYPES.get(phonenumbers.number_type(parsed), "Other type of number"),
    }


def run(args: argparse.Namespace) -> int:
    try:
        info = analyze(args.number, args.region.upper())
    except PhoneError as exc:
        ui.error(str(exc))
        return 1
    ui.header("SHOW INFORMATION PHONE NUMBERS")
    print()
    rows = [
        ("Location", info["location"]), ("Region Code", info["region_code"]),
        ("Timezone", info["timezone"]), ("Operator", info["operator"]),
        ("Valid number", info["valid"]), ("Possible number", info["possible"]),
        ("International format", info["international"]), ("Mobile format", info["mobile_dial"]),
        ("E.164 format", info["e164"]), ("Country code", info["country_code"]),
        ("Local number", info["national_number"]), ("Type", info["type"]),
    ]
    for label, value in rows:
        ui.kv(label, value, width=22)
    return 0


def interactive() -> None:
    number = ui.prompt(f"Enter phone number target {ui.Gr}Ex [+6281xxxxxxxxx]{ui.Wh} :")
    run(argparse.Namespace(number=number, region=DEFAULT_REGION))
