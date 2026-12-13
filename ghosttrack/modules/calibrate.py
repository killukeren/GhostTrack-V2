"""Calibrate - propose rule fixes from real observations.

Used when `selftest` reports a broken rule. For each site, fetch the response
for a username that must exist and one that must not, then look for the most
stable difference:

1. status code differs        -> status_code
2. final URL differs          -> response_url
3. marker text in the page    -> message
4. page title differs         -> title
5. no difference at all       -> disabled

The output is a proposal. Nothing is written automatically.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from .. import html as html_util
from ..http import HttpClient, Response
from ..models import Finding, Status
from .username import _compiled_regex, _subst, load_sites

# Phrases that usually mean "not found". Searched in the body. The two
# Indonesian entries are literal page text from Indonesian sites (Kaskus,
# Tokopedia), kept verbatim on purpose.
_CANDIDATE_PHRASES = (
    "user not found", "page not found", "not found", "doesn't exist",
    "does not exist", "isn't available", "is not available",
    "could not be found", "couldn't find", "no such user",
    "halaman tidak ditemukan", "tidak ditemukan", "toko tidak ditemukan",
    "sorry, this page isn't available", "the page you're looking for",
    "the page you are looking for", "profile not found",
    "currently unavailable", "nothing here", "404",
)

_MAX_MARKER = 90


def _distinguishing_path(url_exists: str, url_missing: str,
                         claimed: str, unclaimed: str) -> str:
    """Find the path fragment that only appears on the 'missing' URL.

    Usernames are normalised first; otherwise every URL looks different
    simply because it embeds a different username.
    """
    if not url_missing or url_missing == url_exists:
        return ""
    normalised_missing = url_missing.replace(unclaimed, "{u}") if unclaimed else url_missing
    normalised_exists = url_exists.replace(claimed, "{u}") if claimed else url_exists

    path_missing = re.sub(r"^https?://[^/]+", "", normalised_missing)
    path_exists = re.sub(r"^https?://[^/]+", "", normalised_exists)
    if path_missing == path_exists:
        return ""

    segments = [s for s in path_missing.split("/") if s and s not in path_exists]
    return "/" + segments[0] if segments else path_missing


def _body_marker(text_exists: str, text_missing: str) -> str:
    """Find a phrase present in the 'missing' body but absent from the other."""
    low_exists = (text_exists or "").lower()
    low_missing = (text_missing or "").lower()
    best = ""
    for phrase in _CANDIDATE_PHRASES:
        if phrase in low_missing and phrase not in low_exists:
            if len(phrase) > len(best):
                best = phrase
    return best[:_MAX_MARKER]


def _propose(client: HttpClient, site: dict) -> dict:
    claimed = str(site.get("username_claimed") or "")
    unclaimed = str(site.get("username_unclaimed") or "")
    if not claimed or not unclaimed:
        return {"name": site["name"], "verdict": "missing-fixtures"}

    def fetch(username: str) -> Response:
        regex = _compiled_regex(site)
        if regex and not regex.search(username):
            return Response(ok=False, error="regex rejected the username")
        url = _subst(site["url"], username)
        headers = site.get("headers") or {}
        method = (site.get("method") or "GET").upper()
        if method == "POST":
            payload = _subst(site.get("payload") or "", username)
            return client.post(url, data=payload or None, headers=headers,
                               cache_key_extra=username)
        return client.get(url, headers=headers, cache_key_extra=username)

    exists = fetch(claimed)
    missing = fetch(unclaimed)

    if not exists.ok or not missing.ok:
        return {"name": site["name"], "verdict": "error",
                "detail": exists.error or missing.error}

    # 1. status code
    if (exists.status_code != missing.status_code
            and 200 <= (exists.status_code or 0) < 300):
        return {"name": site["name"], "verdict": "status_code",
                "found_codes": [exists.status_code],
                "detail": f"exists={exists.status_code} missing={missing.status_code}"}

    # 2. final URL
    marker_url = _distinguishing_path(exists.url, missing.url, claimed, unclaimed)
    if marker_url:
        return {"name": site["name"], "verdict": "response_url",
                "not_found_urls": [marker_url],
                "detail": f"missing redirects to '{marker_url}'"}

    # 3. marker text
    marker = _body_marker(exists.text, missing.text)
    if marker:
        return {"name": site["name"], "verdict": "message",
                "not_found_msgs": [marker],
                "detail": f"marker='{marker}'"}

    # 4. page title (works on sites whose profile is rendered by JavaScript,
    #    because <title> is still delivered by the server)
    title_exists = html_util.title(exists.text).lower()
    title_missing = html_util.title(missing.text).lower()
    if title_exists and title_missing and title_exists != title_missing:
        if claimed.lower() in title_exists and claimed.lower() not in title_missing:
            check = {"type": "title", "must_contain": ["{u}"]}
            if len(title_missing) <= 60:
                check["not_found_msgs"] = [title_missing[:60]]
            return {"name": site["name"], "verdict": "title", "check": check,
                    "detail": f"exists={title_exists[:40]!r} "
                              f"missing={title_missing[:40]!r}"}

    # 5. no difference
    return {"name": site["name"], "verdict": "disabled",
            "detail": f"bodies indistinguishable (exists={len(exists.text)}b "
                      f"missing={len(missing.text)}b)"}


def propose(client: HttpClient, sites: list[dict] | None = None,
            concurrency: int = 12, include_disabled: bool = False) -> list[dict]:
    all_sites = sites if sites is not None else load_sites()
    targets = [site for site in all_sites
               if (include_disabled or not site.get("disabled"))
               and site.get("username_claimed")
               and site.get("username_unclaimed")]

    proposals: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = {pool.submit(_propose, client, site): site for site in targets}
        for future in as_completed(futures):
            site = futures[future]
            try:
                proposals.append(future.result())
            except Exception as exc:  # noqa: BLE001
                proposals.append({"name": site["name"], "verdict": "error",
                                  "detail": f"{type(exc).__name__}: {exc}"})
    return proposals


def to_yaml_block(site: dict, proposal: dict) -> str:
    """Print a YAML block ready to paste for one site."""
    lines = [f"  - name: {site['name']}", f"    url: {site['url']}"]
    if site.get("tags"):
        lines.append(f"    tags: [{', '.join(site['tags'])}]")
    if site.get("regex_check"):
        lines.append(f"    regex_check: {site['regex_check']!r}")

    verdict = proposal["verdict"]
    if verdict == "status_code":
        lines.append(f"    check: {{ type: status_code, "
                     f"found_codes: {proposal['found_codes']} }}")
    elif verdict == "response_url":
        lines.append("    check:")
        lines.append("      type: response_url")
        lines.append(f"      not_found_urls: {proposal['not_found_urls']!r}")
    elif verdict == "message":
        lines.append("    check:")
        lines.append("      type: message")
        lines.append(f"      not_found_msgs: {proposal['not_found_msgs']!r}")
    elif verdict == "title":
        spec = proposal["check"]
        lines.append("    check:")
        lines.append("      type: title")
        lines.append(f"      must_contain: {spec['must_contain']!r}")
        if spec.get("not_found_msgs"):
            lines.append(f"      not_found_msgs: {spec['not_found_msgs']!r}")
    elif verdict == "disabled":
        lines.append("    disabled: true")
        lines.append(f"    disabled_reason: {proposal['detail']!r}")

    if site.get("username_claimed"):
        lines.append(f"    username_claimed: {site['username_claimed']}")
    if site.get("username_unclaimed"):
        lines.append(f"    username_unclaimed: {site['username_unclaimed']}")
    return "\n".join(lines)


def report_finding(name: str, proposal: dict) -> Finding:
    status = {
        "status_code": Status.FOUND,
        "response_url": Status.FOUND,
        "message": Status.FOUND,
        "title": Status.FOUND,
        "disabled": Status.SKIPPED,
    }.get(proposal["verdict"], Status.ERROR)
    return Finding(
        kind="calibrate", key=name, source=name, status=status,
        note=f"{proposal['verdict']}: {proposal.get('detail', '')}",
        data=proposal,
    )
