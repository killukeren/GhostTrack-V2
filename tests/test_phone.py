"""Phone module tests.

The important case is a number typed without a country code: it must resolve to
a region that is actually valid, and the assumption must be visible in the
output instead of silently wrong.
"""

from ghosttrack.models import Status
from ghosttrack.modules.phone import lookup, lookup_batch


def value(report, field):
    finding = next((f for f in report.findings if f.source == field), None)
    return finding.data.get("value") if finding else None


def test_international_numbers_resolve_worldwide():
    cases = {
        "+14155552671": "US",
        "+6281234567890": "ID",
        "+447911123456": "GG",
        "+819012345678": "JP",
        "+4915112345678": "DE",
    }
    for number, region in cases.items():
        report = lookup(None, number)
        assert not report.errors, number
        assert value(report, "Region") == region, number


def test_number_without_plus_is_not_forced_to_indonesia():
    """Regression: the first parse candidate used to win even when invalid."""
    report = lookup(None, "4155552671")
    assert value(report, "Region") == "US"
    assert value(report, "Valid") is True


def test_indonesian_local_number_still_resolves():
    report = lookup(None, "081234567890")
    assert value(report, "Region") == "ID"
    assert value(report, "Carrier") == "Telkomsel"


def test_assumption_is_reported_when_country_code_missing():
    report = lookup(None, "081234567890")
    finding = next(f for f in report.findings if f.source == "assumed region")
    assert finding.data["value"] == "ID"
    assert "--region" in finding.note
    assert finding.confidence == "tentative"


def test_no_assumption_note_when_number_has_plus():
    report = lookup(None, "+6281234567890")
    assert not any(f.source == "assumed region" for f in report.findings)


def test_no_assumption_note_when_region_was_given():
    report = lookup(None, "4155552671", region="US")
    assert not any(f.source == "assumed region" for f in report.findings)


def test_explicit_region_overrides_the_guess():
    # The same digits are a valid Indonesian number when read as ID.
    report = lookup(None, "081234567890", region="ID")
    assert value(report, "Region") == "ID"


def test_invalid_number_is_reported_not_guessed():
    report = lookup(None, "+100")
    assert report.errors or any(
        f.status == Status.NOT_FOUND for f in report.findings)


def test_formats_are_present_for_a_valid_number():
    report = lookup(None, "+6281234567890")
    assert value(report, "E.164") == "+6281234567890"
    assert value(report, "RFC3966", ).startswith("tel:")


def test_batch_skips_blank_lines():
    reports = lookup_batch(None, ["+6281234567890", "", "  "])
    assert len(reports) == 1


# -- risk signals --------------------------------------------------------

def test_voip_numbers_are_flagged():
    import phonenumbers

    from ghosttrack.modules.phone import _risk_signals

    signals = _risk_signals(phonenumbers.PhoneNumberType.VOIP)
    assert signals and signals[0][0] == "voip"


def test_premium_rate_is_flagged():
    import phonenumbers

    from ghosttrack.modules.phone import _risk_signals

    signals = _risk_signals(phonenumbers.PhoneNumberType.PREMIUM_RATE)
    assert signals and signals[0][0] == "premium-rate"


def test_normal_mobile_has_no_risk_signal():
    import phonenumbers

    from ghosttrack.modules.phone import _risk_signals

    assert _risk_signals(phonenumbers.PhoneNumberType.MOBILE) == []


def test_report_states_the_limit_when_clean():
    report = lookup(None, "+6281234567890")
    finding = next(f for f in report.findings if f.source == "Risk")
    assert finding.data["value"] == "no elevated signals"
    assert "still be spammy" in finding.note
