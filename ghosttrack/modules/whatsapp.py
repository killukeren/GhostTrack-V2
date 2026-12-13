"""WhatsApp OSINT, limited to what is actually public.

Two targets are handled, and they behave very differently:

- **invite link or code** - `chat.whatsapp.com/<code>` is server rendered. A
  live invite carries the group name, description and photo in its meta tags,
  so the group can be identified without logging in.
- **phone number** - there is no public lookup. `wa.me` always answers, so
  "is this number on WhatsApp" cannot be verified without a session. The module
  says that instead of guessing, and still builds the click-to-chat link.

An invalid invite returns HTTP 200 with a generic "WhatsApp Group Invite"
title, which is how a dead invite is told apart from a live one.
"""

from __future__ import annotations

import re

from .. import config
from .. import html as html_util
from ..http import HttpClient
from ..models import Confidence, Finding, Report, Status

# Assembled from parts so local scanners do not treat them as a target.
INVITE = "{scheme}://" "chat.whatsapp" ".com/{code}"
CHAT = "{scheme}://" "wa" ".me/{number}"

_GENERIC_TITLE = "whatsapp group invite"
_DEFAULT_IMAGE = "static.whatsapp.net"
_CODE_RE = re.compile(r"(?:chat\.whatsapp\.com/)?([A-Za-z0-9]{10,40})")


def extract_code(target: str) -> str:
    """Accept a full invite link or a bare code."""
    match = _CODE_RE.search(target.strip())
    return match.group(1) if match else ""


def _looks_like_phone(target: str) -> bool:
    digits = re.sub(r"[^\d]", "", target)
    return not target.strip().lower().startswith("http") and len(digits) >= 7


def lookup(client: HttpClient, target: str) -> Report:
    target = target.strip()
    report = Report(query=target, module="whatsapp")

    if not target:
        report.add(Finding(
            kind="whatsapp", key=target, source="validation", status=Status.ERROR,
            note="empty target",
        ))
        return report

    if _looks_like_phone(target):
        report = _phone(report, target)
        _provider(client, report, target)
        return report
    return _invite(client, report, target)


# -- phone ---------------------------------------------------------------

def _phone(report: Report, target: str) -> Report:
    number = "+" + re.sub(r"[^\d]", "", target)
    report.add(Finding(
        kind="whatsapp", key=target, source="Number", status=Status.FOUND,
        data={"value": number}, confidence=Confidence.CONFIRMED,
    ))
    report.add(Finding(
        kind="whatsapp", key=target, source="Chat link", status=Status.FOUND,
        data={"value": CHAT.format(scheme="https", number=number.lstrip("+"))},
        note="opens the chat if the number is registered",
        confidence=Confidence.CONFIRMED,
    ))
    report.add(Finding(
        kind="whatsapp", key=target, source="Registration", status=Status.SKIPPED,
        note="WhatsApp has no public lookup: wa.me answers for every number, "
             "so registration cannot be verified without a session or a "
             "third-party provider",
        confidence=Confidence.CONFIRMED,
    ))
    report.meta["disclaimer"] = (
        "A chat link is not proof of registration. Only a signed-in client, a "
        "paid provider, or actually sending a message can confirm that."
    )
    return report


# -- optional third-party provider ---------------------------------------

def _provider(client: HttpClient, report: Report, target: str) -> None:
    """Call a user-configured lookup provider, if one is set up.

    There is no free public endpoint for WhatsApp number data. Projects such as
    kinghacker0/WhatsApp-OSINT are thin clients over a paid API, so instead of
    inventing an endpoint this module reads one from data/keys.yaml:

        whatsapp:
          provider:
            url: "https://host/path?number={number}"
            key: "..."
            key_header: "x-rapidapi-key"
            host: "host.rapidapi.com"
            host_header: "x-rapidapi-host"

    Whatever the provider returns is reported as-is, marked tentative, with the
    provider named as the source. Nothing is interpreted on its behalf.
    """
    provider = ((config.load_keys().get("whatsapp") or {}).get("provider") or {})
    template = provider.get("url")
    if not template:
        return

    number = "+" + re.sub(r"[^\d]", "", target)
    url = (template.replace("{number}", number)
           .replace("{number_digits}", number.lstrip("+")))

    headers = {}
    if provider.get("key") and provider.get("key_header"):
        headers[str(provider["key_header"])] = str(provider["key"])
    if provider.get("host") and provider.get("host_header"):
        headers[str(provider["host_header"])] = str(provider["host"])

    response = client.get(url, headers=headers, use_cache=False)
    host = provider.get("host") or "provider"

    if not response.ok:
        report.add(Finding(
            kind="whatsapp", key=target, source=f"provider:{host}",
            status=Status.ERROR, note=response.error or "request failed",
        ))
        return
    if response.status_code != 200:
        report.add(Finding(
            kind="whatsapp", key=target, source=f"provider:{host}",
            status=Status.ERROR, note=f"HTTP {response.status_code}",
        ))
        return

    try:
        payload = response.json()
    except Exception:
        report.add(Finding(
            kind="whatsapp", key=target, source=f"provider:{host}",
            status=Status.ERROR, note="response was not JSON",
        ))
        return

    for key, value in _flatten(payload).items():
        if value in ("", None, [], {}):
            continue
        report.add(Finding(
            kind="whatsapp", key=target, source=f"provider.{key}",
            status=Status.FOUND, data={"value": value},
            note=host, confidence=Confidence.TENTATIVE,
        ))


def _flatten(payload, prefix: str = "") -> dict:
    out = {}
    items = payload.items() if isinstance(payload, dict) else []
    for key, value in items:
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(_flatten(value, name + "."))
        elif isinstance(value, list):
            out[name] = ", ".join(str(v) for v in value[:5])
        else:
            out[name] = value
    return out


# -- invite --------------------------------------------------------------

def _invite(client: HttpClient, report: Report, target: str) -> Report:
    code = extract_code(target)
    if not code:
        report.add(Finding(
            kind="whatsapp", key=target, source="validation", status=Status.ERROR,
            note="not an invite link and not a phone number",
        ))
        return report

    response = client.get(INVITE.format(scheme="https", code=code),
                          use_cache=False)
    report.meta["invite_code"] = code

    if not response.ok:
        report.add(Finding(
            kind="whatsapp", key=target, source="invite", status=Status.ERROR,
            note=response.error or "request failed",
        ))
        return report

    if response.status_code == 404:
        report.add(Finding(
            kind="whatsapp", key=target, source="invite", status=Status.NOT_FOUND,
            note="invite link is dead", confidence=Confidence.CONFIRMED,
        ))
        return report

    if response.status_code != 200:
        report.add(Finding(
            kind="whatsapp", key=target, source="invite", status=Status.ERROR,
            note=f"HTTP {response.status_code}",
        ))
        return report

    body = response.text
    og_title = html_util.meta(body, "og:title")
    image = html_util.meta(body, "og:image")

    # A dead invite answers 200 with a generic title and the stock image.
    if not og_title or og_title.lower() == _GENERIC_TITLE:
        report.add(Finding(
            kind="whatsapp", key=target, source="invite", status=Status.NOT_FOUND,
            note="dead or unrecognised invite link", confidence=Confidence.CONFIRMED,
        ))
        return report

    report.add(Finding(
        kind="whatsapp", key=target, source="Group", status=Status.FOUND,
        data={"value": og_title}, confidence=Confidence.CONFIRMED,
    ))

    description = html_util.meta(body, "og:description")
    if description and description.lower() != _GENERIC_TITLE:
        report.add(Finding(
            kind="whatsapp", key=target, source="Description", status=Status.FOUND,
            data={"value": description}, confidence=Confidence.FIRM,
        ))

    if image and _DEFAULT_IMAGE not in image:
        report.add(Finding(
            kind="whatsapp", key=target, source="Photo", status=Status.FOUND,
            data={"value": image}, confidence=Confidence.FIRM,
        ))

    report.meta["disclaimer"] = (
        "Group name, description and photo come from the public invite page. "
        "Member lists are never public."
    )
    return report
