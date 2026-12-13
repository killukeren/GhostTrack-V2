"""Breach module tests.

Providers are stubbed, so nothing leaves the machine. The point is that each
outcome (found / not found / error / skipped) is distinguishable and named.
"""

import json

from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.breach import detect_kind, lookup


class _Stub:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]


def _ok(payload, status=200) -> Response:
    return Response(ok=True, status_code=status, url="local",
                    text=json.dumps(payload))


def _raw(text, status=200) -> Response:
    return Response(ok=True, status_code=status, url="local", text=text)


def value(report, field):
    finding = next((f for f in report.findings if f.source == field), None)
    return finding.data.get("value") if finding else None


# -- target typing -------------------------------------------------------

def test_detect_kind():
    assert detect_kind("a@b.com") == "email"
    assert detect_kind("example.com") == "domain"
    assert detect_kind("someuser") == "username"


# -- domain --------------------------------------------------------------

DOMAIN = {
    "users": 2476973,
    "employees": 1632,
    "last_user_compromised": "2026-12-11T20:11:35.935Z",
    "stealerFamilies": {"total": 50000, "RedLine": 21706, "Raccoon": 11003},
    "thirdPartyDomains": [{"domain": "okta.com", "occurrence": 462}],
    "userPasswords": {"totalPass": 50000, "weak": {"qty": 35464, "perc": 70.93}},
}


def test_domain_report_has_counts_and_families():
    report = lookup(_Stub(_ok(DOMAIN)), "adobe.com")
    assert value(report, "Compromised users") == 2476973
    assert value(report, "Compromised employees") == 1632
    families = value(report, "Stealer families")
    assert families[0] == "RedLine (21706)"
    # the "total" pseudo-entry must not be listed as a family
    assert not any("total" in item for item in families)


def test_domain_lists_third_party_and_password_strength():
    report = lookup(_Stub(_ok(DOMAIN)), "adobe.com")
    assert value(report, "Third-party domains") == ["okta.com (462)"]
    assert "70.93%" in value(report, "Password strength")


def test_domain_with_no_numbers_is_not_found():
    report = lookup(_Stub(_ok({"message": "Not found"})), "empty.example")
    assert any(f.status == Status.NOT_FOUND for f in report.findings)


# -- account -------------------------------------------------------------

ACCOUNT = {
    "message": "infected machine found",
    "total_corporate_services": 4,
    "stealers": [
        {"stealer_family": "RedLine", "date_compromised": "2026-12-10T19:36:56Z",
         "computer_name": "DESKTOP-1", "operating_system": "10"},
        {"stealer_family": "Vidar", "date_compromised": "2026-12-09T10:00:00Z",
         "computer_name": "DESKTOP-2", "operating_system": "11"},
    ],
}


def test_account_lists_stealer_records():
    report = lookup(_Stub(_ok(ACCOUNT)), "someone@example.com",
                     hibp_key="k")  # second call is HIBP, stubbed below
    assert value(report, "Infostealer hits") == 2
    assert any("RedLine" in f.source for f in report.findings)
    assert value(report, "Corporate services seen") == 4


def test_account_without_records_is_not_found():
    stub = _Stub(_ok({"message": "This email is not found"}),
                 _raw("[]", status=404))
    report = lookup(stub, "none@example.com", hibp_key="k")
    assert any(f.status == Status.NOT_FOUND for f in report.findings)


# -- HIBP ----------------------------------------------------------------

def test_hibp_without_key_is_skipped():
    report = lookup(_Stub(_ok(ACCOUNT)), "someone@example.com")
    skipped = [f for f in report.findings if f.status == Status.SKIPPED]
    assert skipped and "HIBP" in skipped[0].source


def test_hibp_404_is_clean_not_breached():
    stub = _Stub(_ok(ACCOUNT), _raw("", status=404))
    report = lookup(stub, "someone@example.com", hibp_key="k")
    finding = next(f for f in report.findings if f.source == "HIBP breaches")
    assert finding.status == Status.NOT_FOUND


def test_hibp_lists_breach_names():
    breaches = [{"Name": "Adobe", "BreachDate": "2013-10-04",
                 "DataClasses": ["Emails", "Passwords"]}]
    stub = _Stub(_ok(ACCOUNT), _ok(breaches))
    report = lookup(stub, "someone@example.com", hibp_key="k")
    names = value(report, "HIBP breaches")
    assert names == ["Adobe (2013-10-04: Emails, Passwords)"]


def test_hibp_rejected_key_is_an_error():
    stub = _Stub(_ok(ACCOUNT), _raw("{}", status=401))
    report = lookup(stub, "someone@example.com", hibp_key="bad")
    finding = next(f for f in report.findings if f.source == "HIBP")
    assert finding.status == Status.ERROR
    assert "rejected" in finding.note


def test_hibp_rate_limit_is_an_error():
    stub = _Stub(_ok(ACCOUNT), _raw("{}", status=429))
    report = lookup(stub, "someone@example.com", hibp_key="k")
    finding = next(f for f in report.findings if f.source == "HIBP")
    assert "rate limited" in finding.note


# -- transport -----------------------------------------------------------

def test_transport_failure_is_an_error():
    stub = _Stub(Response(ok=False, error="Timeout"))
    report = lookup(stub, "adobe.com")
    assert report.errors
    assert "failed" in report.errors[0].note


def test_empty_target_rejected_before_network():
    stub = _Stub(_ok({}))
    report = lookup(stub, "   ")
    assert report.errors
    assert stub.calls == []


def test_disclaimer_does_not_claim_still_valid():
    report = lookup(_Stub(_ok(DOMAIN)), "adobe.com")
    assert "not that they are still valid" in report.meta["disclaimer"]
