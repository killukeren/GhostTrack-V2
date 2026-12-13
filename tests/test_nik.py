"""NIK parser tests.

NIK has no checksum, so the parser only claims what the structure supports.
These tests lock both the happy path and every rejection.
"""

from datetime import date

import pytest

from ghosttrack.models import Status
from ghosttrack.modules.nik import _birth_year, check, load_regions, parse

TODAY = date(2026, 12, 13)

MALE = "3201011501900001"      # Jawa Barat, 15 Jan 1990, male
FEMALE = "3201015501900001"    # same date, day field 55 = 15 + 40


def value(report, field):
    return next(f for f in report.findings if f.source == field).data["value"]


def test_valid_nik_parses_completely():
    report = parse(MALE, today=TODAY)
    assert not report.errors
    assert value(report, "Province") == "Jawa Barat"
    assert value(report, "Birth Date") == "1990-01-15"
    assert value(report, "Gender") == "male"
    assert value(report, "Age") == "36 years"
    assert value(report, "Serial Number") == "0001"


def test_female_day_offset():
    report = parse(FEMALE, today=TODAY)
    assert not report.errors
    assert value(report, "Birth Date") == "1990-01-15"
    assert value(report, "Gender") == "female"


def test_day_of_birth_is_correct():
    # 1990-01-15 was a Monday
    assert value(parse(MALE, today=TODAY), "Day of Birth") == "Monday"


def test_regency_resolved_from_map():
    report = parse("3173011501900001", today=TODAY)   # Jakarta Pusat
    assert value(report, "Province") == "DKI Jakarta"
    assert value(report, "Regency / City") == "Kota Jakarta Pusat"


def test_district_resolved_from_map():
    # NIK district 317301 maps to BPS 3173010
    assert value(parse("3173011501900001", today=TODAY), "District") == "Tanah Abang"


def test_unmapped_regency_reports_code_only():
    report = parse("3299011501900001", today=TODAY)   # 3299 does not exist
    finding = next(f for f in report.findings if f.source == "Regency / City")
    assert finding.data["value"] == "3299"
    assert "not in data/regions.yaml" in finding.note
    assert finding.confidence == "tentative"
    district = next(f for f in report.findings if f.source == "District")
    assert district.confidence == "tentative"


def test_separators_are_removed():
    report = parse("3201 0115 0190 0001", today=TODAY)
    assert not report.errors
    assert value(report, "Birth Date") == "1990-01-15"


# -- rejections ----------------------------------------------------------

@pytest.mark.parametrize("bad", [
    "320101150190000",     # 15 digits
    "32010115019000011",   # 17 digits
    "",                    # empty
])
def test_wrong_length_rejected(bad):
    report = parse(bad, today=TODAY)
    assert report.errors
    assert "expected 16 digits" in report.errors[0].note


def test_unknown_province_rejected():
    report = parse("9901011501900001", today=TODAY)
    assert report.errors
    assert "unknown province code 99" in report.errors[0].note


def test_day_field_40_is_invalid():
    report = parse("3201014001900001", today=TODAY)
    assert report.errors
    assert "invalid day field 40" in report.errors[0].note


def test_day_field_72_is_invalid():
    report = parse("3201017201900001", today=TODAY)
    assert report.errors
    assert "invalid day field 72" in report.errors[0].note


def test_month_13_rejected():
    report = parse("3201011513900001", today=TODAY)
    assert report.errors
    assert "invalid month field 13" in report.errors[0].note


def test_impossible_calendar_date_rejected():
    report = parse("3201013002900001", today=TODAY)   # 30 February
    assert report.errors
    assert "not a real date" in report.errors[0].note


def test_leap_day_accepted():
    report = parse("3201012902960001", today=TODAY)   # 29 Feb 1996
    assert not report.errors
    assert value(report, "Birth Date") == "1996-02-29"


# -- year resolution -----------------------------------------------------

def test_two_digit_year_in_the_past_century():
    assert _birth_year(99, 1, 15, TODAY) == 1999


def test_two_digit_year_in_this_century():
    assert _birth_year(5, 1, 15, TODAY) == 2005


def test_future_date_falls_back_a_century():
    # Day/month later this year than "today" must not produce a future birth
    assert _birth_year(26, 12, 31, TODAY) == 1926


# -- helpers -------------------------------------------------------------

def test_check_returns_bool():
    assert check(MALE) is True
    assert check("123") is False


def test_batch_parses_each_entry():
    from ghosttrack.modules.nik import parse_batch

    reports = parse_batch([MALE, FEMALE], load_regions())
    assert len(reports) == 2
    assert all(not r.errors for r in reports)


def test_disclaimer_states_the_limit():
    report = parse(MALE, today=TODAY)
    assert "no checksum" in report.meta["disclaimer"]
    assert "offline" in report.meta["disclaimer"]


def test_papua_recoding_is_disclosed():
    report = parse("9401011501900001", today=TODAY)
    notes = [f for f in report.findings if f.source == "note"]
    assert notes and "2022" in notes[0].data["value"]
