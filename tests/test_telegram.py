"""Telegram public profile tests. Stubbed HTML, no network."""

from ghosttrack.http import Response
from ghosttrack.models import Status
from ghosttrack.modules.telegram import lookup

PROFILE = """
<html><head>
<title>Telegram News</title>
<meta property="og:image" content="https://cdn.example/photo.jpg">
</head><body>
<div class="tgme_page_title"><span dir="auto">Telegram News</span></div>
<div class="tgme_page_extra">8 963 279 subscribers</div>
<div class="tgme_page_description">The official Telegram on Telegram.</div>
<a class="tgme_action_button_new">View in Telegram</a>
</body></html>
"""

MISSING = """
<html><head><title>Telegram: Contact @nobody</title>
<meta property="og:image" content="https://telegram.org/img/t_logo.png">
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


def test_public_channel_metadata():
    report = lookup(_Stub(_ok(PROFILE)), "telegram")
    assert not report.errors
    assert value(report, "Title") == "Telegram News"
    assert value(report, "Audience") == "8 963 279 subscribers"
    assert value(report, "Bio").startswith("The official")
    assert value(report, "Kind") == "channel"
    assert value(report, "Photo") == "https://cdn.example/photo.jpg"


def test_missing_username_is_not_found():
    report = lookup(_Stub(_ok(MISSING)), "nobody")
    finding = next(f for f in report.findings if f.source == "username")
    assert finding.status == Status.NOT_FOUND


def test_telegram_logo_is_not_reported_as_a_photo():
    report = lookup(_Stub(_ok(MISSING)), "nobody")
    assert value(report, "Photo") is None


def test_group_kind_from_members():
    body = PROFILE.replace("subscribers", "members")
    report = lookup(_Stub(_ok(body)), "agroup")
    assert value(report, "Kind") == "group"


def test_at_prefix_is_stripped():
    stub = _Stub(_ok(PROFILE))
    lookup(stub, "@telegram")
    assert stub.calls[0][0].endswith("/telegram")


def test_transport_failure_is_an_error():
    report = lookup(_Stub(Response(ok=False, error="Timeout")), "telegram")
    assert report.errors


def test_empty_username_rejected_without_network():
    stub = _Stub(_ok(PROFILE))
    report = lookup(stub, "  ")
    assert report.errors
    assert stub.calls == []
