"""WhatsApp public-data tests: invite groups, and honest phone handling."""

from ghosttrack import config
from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.whatsapp import extract_code, lookup

LIVE_INVITE = """
<html><head>
<title>My Study Group</title>
<meta property="og:title" content="My Study Group">
<meta property="og:description" content="Join our group on WhatsApp">
<meta property="og:image" content="https://pps.whatsapp.net/v/t61.24694-24/photo.jpg">
</head><body></body></html>
"""

DEAD_INVITE = """
<html><head>
<title>WhatsApp Group Invite</title>
<meta property="og:description" content="WhatsApp Group Invite">
<meta property="og:image" content="https://static.whatsapp.net/rsrc.php/v4/yO/r/x.png">
</head><body></body></html>
"""


class _Stub:
    def __init__(self, response: Response):
        self.response = response
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def _ok(body: str, status: int = 200) -> Response:
    return Response(ok=True, status_code=status, url="local", text=body)


def value(report, field):
    finding = next((f for f in report.findings if f.source == field), None)
    return finding.data.get("value") if finding else None


# -- helpers -------------------------------------------------------------

def test_extract_code_from_link_and_bare_code():
    assert extract_code("https://chat.whatsapp.com/AbCdEf123456") == "AbCdEf123456"
    assert extract_code("AbCdEf123456") == "AbCdEf123456"
    assert extract_code("https://example.com/x") == ""


# -- invites -------------------------------------------------------------

def test_live_invite_reports_group_details():
    report = lookup(_Stub(_ok(LIVE_INVITE)), "https://chat.whatsapp.com/AbCdEf123456")
    assert not report.errors
    assert value(report, "Group") == "My Study Group"
    assert value(report, "Description").startswith("Join our group")
    assert value(report, "Photo").startswith("https://pps.whatsapp.net")


def test_dead_invite_is_not_found():
    report = lookup(_Stub(_ok(DEAD_INVITE)), "AbCdEf123456")
    finding = next(f for f in report.findings if f.source == "invite")
    assert finding.status == Status.NOT_FOUND


def test_invite_404_is_not_found():
    report = lookup(_Stub(_ok("", status=404)), "AbCdEf123456")
    assert any(f.status == Status.NOT_FOUND for f in report.findings)


def test_invite_transport_failure_is_an_error():
    report = lookup(_Stub(Response(ok=False, error="Timeout")), "AbCdEf123456")
    assert report.errors


# -- phone ---------------------------------------------------------------

def test_phone_builds_a_chat_link_and_refuses_to_claim_registration():
    report = lookup(_Stub(_ok("")), "+62 812-3456-7890")
    assert value(report, "Number") == "+6281234567890"
    assert value(report, "Chat link") == "https://wa.me/6281234567890"
    skipped = next(f for f in report.findings if f.source == "Registration")
    assert skipped.status == Status.SKIPPED
    assert "no public lookup" in skipped.note


def test_phone_without_provider_makes_no_request():
    stub = _Stub(_ok(""))
    lookup(stub, "+6281234567890")
    assert stub.calls == []


# -- optional provider ---------------------------------------------------

def test_provider_results_are_reported_and_marked_tentative(monkeypatch):
    monkeypatch.setattr(config, "load_keys", lambda: {
        "whatsapp": {"provider": {
            "url": "https://provider.example/lookup?number={number_digits}",
            "key": "k",
            "key_header": "x-rapidapi-key",
            "host": "provider.example",
            "host_header": "x-rapidapi-host",
        }}
    })

    stub = _Stub(_ok('{"exists": true, "about": "hi", "photo": {"url": "p.jpg"}}'))
    report = lookup(stub, "+6281234567890")

    assert value(report, "provider.exists") is True
    assert value(report, "provider.about") == "hi"
    assert value(report, "provider.photo.url") == "p.jpg"

    finding = next(f for f in report.findings if f.source.startswith("provider."))
    assert finding.confidence == "tentative"

    url, kwargs = stub.calls[0]
    assert url.endswith("number=6281234567890")
    assert kwargs["headers"]["x-rapidapi-key"] == "k"


def test_provider_error_is_reported(monkeypatch):
    monkeypatch.setattr(config, "load_keys", lambda: {
        "whatsapp": {"provider": {"url": "https://p.example/{number}"}}
    })
    report = lookup(_Stub(_ok("{}", status=402)), "+6281234567890")
    finding = next(f for f in report.findings if f.source.startswith("provider:"))
    assert finding.status == Status.ERROR
    assert "402" in finding.note


def test_no_provider_configured_adds_nothing_extra(monkeypatch):
    monkeypatch.setattr(config, "load_keys", lambda: {})
    stub = _Stub(_ok(""))
    report = lookup(stub, "+6281234567890")
    assert stub.calls == []
    assert not any(f.source.startswith("provider") for f in report.findings)
