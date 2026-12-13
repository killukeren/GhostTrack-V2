"""Minimal HTML reading.

No heavy parser: only `<title>` and `<meta>` are needed. Regex is enough and
deliberately tolerant, because markup from large sites is rarely tidy.
"""

from __future__ import annotations

import re
from html import unescape

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_OG_TITLE_RE = re.compile(
    r"<meta[^>]+(?:property|name)=[\"']og:title[\"'][^>]*>", re.IGNORECASE)
_CONTENT_RE = re.compile(r"content=[\"']([^\"']*)", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _WS_RE.sub(" ", unescape(text or "")).strip()


def meta(html: str, key: str) -> str:
    """Return the content of a `<meta property|name="key">` tag."""
    pattern = re.compile(
        r"<meta[^>]+(?:property|name)=[\"']" + re.escape(key)
        + r"[\"'][^>]*content=[\"']([^\"']*)", re.IGNORECASE)
    match = pattern.search(html or "")
    if match:
        return _clean(match.group(1))

    # Some pages put content before the property attribute.
    pattern = re.compile(
        r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*(?:property|name)=[\"']"
        + re.escape(key) + r"[\"']", re.IGNORECASE)
    match = pattern.search(html or "")
    return _clean(match.group(1)) if match else ""


def first(html: str, pattern: str) -> str:
    """Return the first capture group of a regex, cleaned, or ''."""
    match = re.search(pattern, html or "", re.IGNORECASE | re.DOTALL)
    return _clean(unescape(match.group(1))) if match else ""


def title(html: str) -> str:
    """Page title: `og:title` when present (usually more specific), else
    the `<title>` tag."""
    if not html:
        return ""

    og = _OG_TITLE_RE.search(html)
    if og:
        content = _CONTENT_RE.search(og.group(0))
        if content:
            value = _clean(content.group(1))
            if value:
                return value

    match = _TITLE_RE.search(html)
    if match:
        return _clean(match.group(1))
    return ""
