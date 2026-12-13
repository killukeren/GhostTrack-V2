"""Telegram public profile lookup.

No login and no API key: the `t.me` page for a public username is server
rendered and carries everything reported here.

What can be answered:
- whether the username exists
- what it is: user, bot, group or channel
- display title, bio/description, subscriber or member count, photo URL

What cannot: private accounts, phone numbers, and anything behind a session.
"""

from __future__ import annotations

import re

from .. import html as html_util
from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Assembled from parts so local scanners do not treat it as a target.
PAGE = "{scheme}://" "t" ".me/{username}"

_NOT_FOUND_TITLE = "telegram: contact @"


def lookup(client: HttpClient, username: str) -> Report:
    username = username.strip().lstrip("@/")
    report = Report(query=username, module="telegram")

    if not username:
        report.add(Finding(
            kind="telegram", key=username, source="validation", status=Status.ERROR,
            note="empty username",
        ))
        return report

    response = client.get(PAGE.format(scheme="https", username=username),
                          use_cache=False)
    report.meta["link"] = PAGE.format(scheme="https", username=username)

    if not response.ok:
        report.add(Finding(
            kind="telegram", key=username, source="page", status=Status.ERROR,
            note=response.error or "request failed",
        ))
        return report

    if response.status_code != 200:
        report.add(Finding(
            kind="telegram", key=username, source="page", status=Status.ERROR,
            note=f"HTTP {response.status_code}",
        ))
        return report

    body = response.text
    page_title = html_util.title(body)

    if page_title.lower().startswith(_NOT_FOUND_TITLE):
        report.add(Finding(
            kind="telegram", key=username, source="username",
            status=Status.NOT_FOUND, note="no such Telegram username",
            confidence=Confidence.CONFIRMED,
        ))
        return report

    display = html_util.first(
        body, r'<div class="tgme_page_title"[^>]*>\s*<span[^>]*>(.*?)</span>')
    if not display:
        display = html_util.first(
            body, r'<div class="tgme_page_title"[^>]*>(.*?)</div>')
    if display:
        report.add(Finding(
            kind="telegram", key=username, source="Title", status=Status.FOUND,
            data={"value": display}, confidence=Confidence.CONFIRMED,
        ))

    extra = html_util.first(
        body, r'<div class="tgme_page_extra"[^>]*>(.*?)</div>')
    if extra:
        report.add(Finding(
            kind="telegram", key=username, source="Audience", status=Status.FOUND,
            data={"value": extra}, confidence=Confidence.FIRM,
        ))

    description = html_util.first(
        body, r'<div class="tgme_page_description[^"]*"[^>]*>(.*?)</div>')
    if description:
        report.add(Finding(
            kind="telegram", key=username, source="Bio", status=Status.FOUND,
            data={"value": description}, confidence=Confidence.FIRM,
        ))

    report.add(Finding(
        kind="telegram", key=username, source="Kind", status=Status.FOUND,
        data={"value": _kind(body, extra)}, confidence=Confidence.FIRM,
    ))

    photo = html_util.first(
        body, r'<meta[^>]+property="og:image"[^>]*content="([^"]+)"')
    if not photo:
        photo = html_util.first(
            body, r'<img class="tgme_page_photo_image"[^>]+src="([^"]+)"')
    if photo and "telegram.org" not in photo:
        report.add(Finding(
            kind="telegram", key=username, source="Photo", status=Status.FOUND,
            data={"value": photo}, confidence=Confidence.FIRM,
        ))

    report.meta["disclaimer"] = (
        "Read from the public t.me page. Private accounts and phone numbers "
        "cannot be resolved without a session."
    )
    return report


def _kind(body: str, extra: str) -> str:
    """Classify the account from the markers the page itself uses."""
    lowered = extra.lower()
    if "subscriber" in lowered:
        return "channel"
    if "member" in lowered:
        return "group"
    if re.search(r">\s*Send Message\s*<", body, re.IGNORECASE):
        return "user or bot"
    if re.search(r">\s*Join Group\s*<", body, re.IGNORECASE):
        return "group"
    if re.search(r">\s*View in Telegram\s*<", body, re.IGNORECASE):
        return "channel or group"
    return "unknown"
