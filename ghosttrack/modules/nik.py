"""NIK parser (Indonesian national ID number).

NIK layout, 16 digits:

    PP RR SS DD MM YY NNNN

    PP    province code
    RR    regency / city code (PP + RR form the 4-digit region code)
    SS    district code (PP + RR + SS form the 6-digit region code)
    DD    day of birth, with +40 added for female holders
    MM    month of birth
    YY    two-digit year of birth
    NNNN  serial number

Everything here runs offline on purpose: a NIK is personal data, so nothing
is sent anywhere. Region names come from data/regions.yaml. A code that is
not in that file is shown raw rather than guessed.

A NIK carries no checksum, so validation is limited to structure and calendar
sanity. That limit is stated in the output instead of being hidden.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from .. import config
from ..models import Confidence, Finding, Report, Status

REGIONS_FILE = config.PROJECT_DIR / "data" / "regions.yaml"

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
             "Saturday", "Sunday")


def load_regions(path: Path | None = None) -> dict[str, dict[str, object]]:
    path = Path(path or REGIONS_FILE)
    if not path.exists():
        raise FileNotFoundError(f"region file not found: {path}")
    with open(path, "r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    districts: dict[str, object] = {}
    for key, value in (raw.get("districts") or {}).items():
        code = str(key).zfill(6)
        # A list means several districts collapse onto this NIK code.
        districts[code] = [str(v) for v in value] if isinstance(value, list) else str(value)

    return {
        "provinces": {str(k).zfill(2): str(v) for k, v in (raw.get("provinces") or {}).items()},
        "regencies": {str(k).zfill(4): str(v) for k, v in (raw.get("regencies") or {}).items()},
        "districts": districts,
    }


def _clean(nik: str) -> str:
    """Strip the separators people type by habit, keep the digits."""
    return "".join(ch for ch in str(nik) if ch.isdigit())


def _birth_year(two_digits: int, month: int, day: int, today: date) -> int:
    """Resolve a two-digit year to a full one.

    Pick the most recent candidate that is not in the future. A NIK cannot
    describe someone born after today, so a future date means the earlier
    century.
    """
    candidates = (1900 + two_digits, 2000 + two_digits)
    in_past = []
    for year in candidates:
        try:
            if date(year, month, day) <= today:
                in_past.append(year)
        except ValueError:
            continue
    if in_past:
        return max(in_past)
    return candidates[0]


def _age(dob: date, today: date) -> int:
    years = today.year - dob.year
    if (today.month, today.day) < (dob.month, dob.day):
        years -= 1
    return years


def parse(nik: str, regions: dict | None = None,
          today: date | None = None) -> Report:
    report = Report(query=str(nik), module="nik")
    today = today or date.today()
    digits = _clean(nik)

    # -- structure ------------------------------------------------------
    if len(digits) != 16:
        report.add(Finding(
            kind="nik", key=str(nik), source="format", status=Status.ERROR,
            note=f"expected 16 digits, got {len(digits)}",
        ))
        return report
    if digits != str(nik).strip():
        report.add(Finding(
            kind="nik", key=str(nik), source="format", status=Status.FOUND,
            data={"value": "separators removed"}, confidence=Confidence.CONFIRMED,
        ))

    data = regions if regions is not None else load_regions()

    province_code = digits[0:2]
    regency_code = digits[0:4]
    district_code = digits[0:6]
    # -- province -------------------------------------------------------
    province_name = data["provinces"].get(province_code)
    if not province_name:
        report.add(Finding(
            kind="nik", key=str(nik), source="province", status=Status.ERROR,
            note=f"unknown province code {province_code}",
        ))
        return report

    report.add(Finding(
        kind="nik", key=str(nik), source="Province", status=Status.FOUND,
        data={"value": province_name}, note=f"code {province_code}",
        confidence=Confidence.CONFIRMED,
    ))

    # -- regency / district --------------------------------------------
    regency_name = data["regencies"].get(regency_code)
    district = data["districts"].get(district_code)

    if isinstance(district, list):
        # NIK only carries two digits for the district; BPS uses three, so
        # several kecamatan collapse onto one code. Name the first, count the
        # rest, and keep the full list in the note.
        district_name = f"{district[0]} (+{len(district) - 1})"
        district_note = (f"code {district_code}: "
                         + ", ".join(district[:3])
                         + (" ..." if len(district) > 3 else ""))
        district_confidence = Confidence.TENTATIVE
    elif isinstance(district, str):
        district_name = district
        district_note = f"code {district_code}"
        district_confidence = Confidence.CONFIRMED
    else:
        district_name = ""
        district_note = "code only: not in data/regions.yaml"
        district_confidence = Confidence.TENTATIVE
    if regency_name:
        report.add(Finding(
            kind="nik", key=str(nik), source="Regency / City", status=Status.FOUND,
            data={"value": regency_name}, note=f"code {regency_code}",
            confidence=Confidence.CONFIRMED,
        ))
    else:
        report.add(Finding(
            kind="nik", key=str(nik), source="Regency / City", status=Status.FOUND,
            data={"value": regency_code}, confidence=Confidence.TENTATIVE,
            note="code only: not in data/regions.yaml",
        ))

    report.add(Finding(
        kind="nik", key=str(nik), source="District", status=Status.FOUND,
        data={"value": district_name or district_code},
        note=district_note,
        confidence=district_confidence,
    ))

    # -- birth data -----------------------------------------------------
    day_raw = int(digits[6:8])
    female = day_raw > 40
    day = day_raw - 40 if female else day_raw
    month = int(digits[8:10])
    year_two = int(digits[10:12])

    if day_raw == 40 or not 1 <= day <= 31:
        report.add(Finding(
            kind="nik", key=str(nik), source="birth day", status=Status.ERROR,
            note=f"invalid day field {day_raw:02d}",
        ))
        return report
    if not 1 <= month <= 12:
        report.add(Finding(
            kind="nik", key=str(nik), source="birth month", status=Status.ERROR,
            note=f"invalid month field {month:02d}",
        ))
        return report

    year = _birth_year(year_two, month, day, today)
    try:
        dob = date(year, month, day)
    except ValueError:
        report.add(Finding(
            kind="nik", key=str(nik), source="birth date", status=Status.ERROR,
            note=f"{year:04d}-{month:02d}-{day:02d} is not a real date",
        ))
        return report

    report.add(Finding(
        kind="nik", key=str(nik), source="Birth Date", status=Status.FOUND,
        data={"value": dob.isoformat()}, confidence=Confidence.FIRM,
    ))
    report.add(Finding(
        kind="nik", key=str(nik), source="Day of Birth", status=Status.FOUND,
        data={"value": _WEEKDAYS[dob.weekday()]}, confidence=Confidence.FIRM,
    ))
    report.add(Finding(
        kind="nik", key=str(nik), source="Gender", status=Status.FOUND,
        data={"value": "female" if female else "male"},
        note=f"day field {day_raw:02d}",
        confidence=Confidence.CONFIRMED,
    ))
    report.add(Finding(
        kind="nik", key=str(nik), source="Age", status=Status.FOUND,
        data={"value": f"{_age(dob, today)} years"}, confidence=Confidence.FIRM,
    ))
    report.add(Finding(
        kind="nik", key=str(nik), source="Serial Number", status=Status.FOUND,
        data={"value": digits[12:16]}, confidence=Confidence.CONFIRMED,
    ))

    # -- caveats --------------------------------------------------------
    if province_code in {"93", "94", "95", "96"}:
        report.add(Finding(
            kind="nik", key=str(nik), source="note", status=Status.FOUND,
            data={"value": "province created by the 2022 Papua split"},
            note="regency and district names for this code are not in the "
                 "dataset, so they are shown raw",
            confidence=Confidence.CONFIRMED,
        ))
    elif province_code in {"91", "92"}:
        report.add(Finding(
            kind="nik", key=str(nik), source="note", status=Status.FOUND,
            data={"value": "pre-2022 Papua numbering"},
            note="names follow the administration at issuance; regencies "
                 "moved to 93/94/95 keep their old code here",
            confidence=Confidence.CONFIRMED,
        ))

    report.meta["disclaimer"] = (
        "A NIK has no checksum. This checks structure and calendar sanity only; "
        "it cannot prove the number is registered to anyone. NIK is personal "
        "data, and parsing stays entirely offline."
    )
    return report


def parse_batch(niks: list[str], regions: dict | None = None) -> list[Report]:
    data = regions if regions is not None else load_regions()
    return [parse(nik, data) for nik in niks if str(nik).strip()]


def check(nik: str) -> bool:
    """True when the NIK parses cleanly. Handy for one-line checks."""
    return not parse(nik).errors
