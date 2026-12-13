"""Pwned Passwords tests.

The contract that matters most: only 5 hex characters leave the machine, and
the password itself never appears in the report.
"""

from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.pwned import lookup, sha1_upper

KNOWN = "5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8"  # sha1("password")


class _Stub:
    def __init__(self, body: str, status: int = 200, ok: bool = True):
        self.response = Response(ok=ok, status_code=status, url="local", text=body)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def value(report, field):
    finding = next((f for f in report.findings if f.source == field), None)
    return finding.data.get("value") if finding else None


def test_sha1_of_password_matches_the_known_vector():
    assert sha1_upper("password") == KNOWN


def test_only_the_five_character_prefix_is_sent():
    stub = _Stub(f"{KNOWN[5:]}:3\n")
    lookup(stub, "password")
    url = stub.calls[0][0]
    assert "5BAA6" in url
    assert KNOWN[5:] not in url


def test_matching_suffix_reports_the_count():
    stub = _Stub(f"FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF:1\n{KNOWN[5:]}:42\n")
    report = lookup(stub, "password")
    assert value(report, "Password exposed") == 42


def test_absent_suffix_is_not_found():
    stub = _Stub("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF:1\n")
    report = lookup(stub, "password")
    finding = next(f for f in report.findings if f.source == "Password exposed")
    assert finding.status == Status.NOT_FOUND
    assert finding.data["value"] == 0


def test_padded_empty_rows_are_ignored():
    # Add-Padding returns rows with a zero count for unused suffixes.
    stub = _Stub(f"00000000000000000000000000000000000:0\n{KNOWN[5:]}:7\n")
    report = lookup(stub, "password")
    assert value(report, "Password exposed") == 7


def test_hash_input_skips_the_password_path_entirely():
    stub = _Stub(f"{KNOWN[5:]}:5\n")
    report = lookup(stub, sha1_hash=KNOWN.lower())
    assert value(report, "Password exposed") == 5


def test_invalid_hash_is_rejected_before_network():
    stub = _Stub("")
    report = lookup(stub, sha1_hash="not-a-hash")
    assert report.errors
    assert stub.calls == []


def test_no_input_is_an_error():
    report = lookup(_Stub(""))
    assert report.errors
    assert "no password" in report.errors[0].note


def test_unreadable_body_is_an_error_not_clean():
    report = lookup(_Stub("<html>captcha</html>"), "password")
    assert report.errors
    assert "expected format" in report.errors[0].note


def test_transport_failure_is_an_error():
    report = lookup(_Stub("", ok=False))
    assert report.errors


def test_password_never_appears_in_the_report():
    stub = _Stub(f"{KNOWN[5:]}:9\n")
    report = lookup(stub, "hunter2")
    blob = str(report.to_dict())
    assert "hunter2" not in blob
    assert report.query == "(hidden)"


def test_disclaimer_states_the_limit():
    stub = _Stub(f"{KNOWN[5:]}:9\n")
    report = lookup(stub, "password")
    assert "k-anonymity" in report.meta["disclaimer"]
    assert "not that it is safe" in report.meta["disclaimer"]
