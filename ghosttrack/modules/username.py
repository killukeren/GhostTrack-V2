"""Username tracking - a rule engine, not `200 == exists`.

Each site signals "no such user" in its own way:
- status_code  : answers 404 / 410
- message      : answers 200 but the body carries a "not found" phrase
- response_url : answers 200 but redirects to /login or /error
- title        : `<title>` / `og:title` proves the profile or the error page
- api          : a JSON endpoint that tells the truth
- combine      : several signals must agree

Rules live in data/sites.yaml together with a sample username that exists and
one that does not, so `ghosttrack selftest` can prove the rule still holds.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

from .. import config
from .. import html as html_util
from ..http import HttpClient, Response
from ..models import Confidence, Finding, Report, Status


# -- loading -------------------------------------------------------------

def load_sites(path: Path | None = None,
               include_imported: bool = False) -> list[dict]:
    """Load the curated rules, then the imported Maigret rules.

    Curated entries win on a name clash. Each entry is tagged with `_origin`
    so a scan can prefer the hand-maintained rules.
    """
    path = Path(path or config.SITES_FILE)

    def read(file: Path) -> list[dict]:
        if not file.exists():
            return []
        with open(file, "r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle) or {}
        if isinstance(raw, dict):
            raw = raw.get("sites") or []
        return [s for s in raw if isinstance(s, dict) and s.get("name")]

    curated = read(path)
    if not curated and not path.exists():
        raise FileNotFoundError(f"sites file not found: {path}")
    for site in curated:
        site["_origin"] = "curated"

    if not include_imported:
        return curated

    imported_file = path.parent / "sites_maigret.yaml"
    seen = {s["name"].lower() for s in curated}
    imported = []
    for site in read(imported_file):
        if site["name"].lower() in seen:
            continue
        site["_origin"] = "imported"
        imported.append(site)
    return curated + imported


def _compiled_regex(site: dict) -> re.Pattern | None:
    pattern = site.get("regex_check")
    if not pattern:
        return None
    try:
        return re.compile(pattern)
    except re.error:
        return None


# -- detection -----------------------------------------------------------

def _subst(value: str, username: str) -> str:
    """Replace the `{u}` and `{}` placeholders with the username."""
    return (value or "").replace("{u}", username).replace("{}", username)


def _pointer(data, pointer: str):
    cursor = data
    for part in [p for p in (pointer or "").split(".") if p]:
        if isinstance(cursor, dict):
            cursor = cursor.get(part)
        elif isinstance(cursor, list):
            if part.isdigit():
                index = int(part)
                cursor = cursor[index] if index < len(cursor) else None
            else:
                cursor = None
        else:
            return None
        if cursor is None:
            return None
    return cursor


def _truthy(cursor) -> bool:
    if cursor is None or cursor is False:
        return False
    if isinstance(cursor, (list, dict, str)):
        return len(cursor) > 0
    return True


def _detect(site: dict, resp: Response, username: str = "") -> tuple[str, str]:
    """Return (status, detail). Never guess when the evidence is thin."""
    if not resp.ok:
        return Status.ERROR, resp.error or "request failed"

    check = site.get("check") or {}
    kind = check.get("type", "status_code")

    if kind == "status_code":
        found_codes = set(check.get("found_codes") or [200])
        code = resp.status_code or 0
        if code in found_codes:
            return Status.FOUND, f"HTTP {code}"
        return Status.NOT_FOUND, f"HTTP {code}"

    if kind == "message":
        body = resp.lower
        missing = [_subst(m, username).lower()
                   for m in (check.get("not_found_msgs") or [])]
        if any(m and m in body for m in missing):
            return Status.NOT_FOUND, "not-found marker present"
        present = [_subst(m, username).lower()
                   for m in (check.get("found_msgs") or [])]
        if present and not any(m and m in body for m in present):
            return Status.UNKNOWN, "no positive marker in the body"
        if resp.truncated:
            # A negative marker may sit in the unread tail. Never conclude
            # "found" from half the page.
            return Status.UNKNOWN, "body truncated, marker cannot be confirmed"
        return Status.FOUND, f"HTTP {resp.status_code}, no not-found marker"

    if kind == "response_url":
        final = (resp.url or "").lower()
        for marker in (check.get("not_found_urls") or []):
            needle = _subst(marker, username).lower()
            if needle and needle in final:
                return Status.NOT_FOUND, "redirected to a not-found page"
        return Status.FOUND, f"HTTP {resp.status_code}"

    if kind == "title":
        page = html_util.title(resp.text).lower()
        if not page:
            return Status.UNKNOWN, "page has no title"

        negative = [_subst(m, username).lower()
                    for m in (check.get("not_found_msgs") or [])]
        if any(m and m in page for m in negative):
            return Status.NOT_FOUND, f"generic title: {page[:70]!r}"

        required = [_subst(m, username).lower()
                    for m in (check.get("must_contain") or [])]
        if required and not all(m and m in page for m in required):
            # The title does not prove ownership. Do not force "found", and
            # do not claim absence either.
            return Status.UNKNOWN, f"title without the username: {page[:70]!r}"

        return Status.FOUND, f"title contains the username: {page[:70]!r}"

    if kind == "api":
        try:
            payload = resp.json()
        except Exception:
            return Status.UNKNOWN, "response is not JSON"

        pointer = (check.get("json_pointer") or "").replace("{u}", username)
        cursor = _pointer(payload, pointer)

        if check.get("absent_means_not_found") and cursor is None:
            return Status.NOT_FOUND, "field absent from the response"

        if "found_values" in check:
            if cursor in check["found_values"]:
                return Status.FOUND, "API confirms the account"
            return Status.NOT_FOUND, "API rejects the account"

        if _truthy(cursor):
            return Status.FOUND, "API returned data"
        return Status.NOT_FOUND, "API returned nothing"

    if kind == "combine":
        signals = check.get("signals") or []
        if not signals:
            return Status.UNKNOWN, "combine rule with no signals"

        verdicts, details = [], []
        for signal in signals:
            status, _ = _detect({"check": signal}, resp, username)
            verdicts.append(status)
            details.append(f"{signal.get('type')}={status}")

        if all(v == Status.FOUND for v in verdicts):
            return Status.FOUND, "; ".join(details)
        if all(v == Status.NOT_FOUND for v in verdicts):
            return Status.NOT_FOUND, "; ".join(details)
        if any(v == Status.ERROR for v in verdicts):
            return Status.ERROR, "; ".join(details)
        return Status.UNKNOWN, "signals disagree: " + "; ".join(details)

    return Status.UNKNOWN, f"unknown rule type: {kind}"


def _check_site(client: HttpClient, site: dict, username: str) -> Finding:
    name = site["name"]
    username = str(username)
    url_template = site.get("url", "")

    if site.get("disabled"):
        return Finding(
            kind="username", key=username, source=name, status=Status.SKIPPED,
            note=site.get("disabled_reason") or "requires a login / unreliable",
            confidence=Confidence.TENTATIVE,
            evidence={"disabled": True},
        )

    # Sites that only answer once signed in. Run the rule when a session for
    # this domain exists; otherwise say so honestly.
    if site.get("requires_auth"):
        probe_url = _subst(site.get("api_url") or url_template, username)
        if not client.has_session_for(probe_url):
            return Finding(
                kind="username", key=username, source=name, status=Status.SKIPPED,
                note="requires a login session (use --cookies)",
                confidence=Confidence.CONFIRMED,
                evidence={"requires_auth": True},
            )

    regex = _compiled_regex(site)
    if regex and not regex.search(username):
        return Finding(
            kind="username", key=username, source=name, status=Status.SKIPPED,
            note="username does not match the site's format",
            confidence=Confidence.CONFIRMED,
        )

    url = _subst(url_template, username)
    # API rules sometimes use a different endpoint than the profile page.
    request_url = _subst(site.get("api_url") or "", username) or url
    method = (site.get("method") or "GET").upper()
    headers = site.get("headers") or {}

    if method == "POST":
        payload = _subst(site.get("payload") or "", username)
        json_body = site.get("json_body")
        if isinstance(json_body, dict):
            json_body = {k: _subst(str(v), username) for k, v in json_body.items()}
        response = client.post(
            request_url, data=payload or None, json_body=json_body,
            headers=headers, allow_redirects=True, cache_key_extra=username,
        )
    else:
        response = client.get(
            request_url, headers=headers, allow_redirects=True,
            cache_key_extra=username,
        )

    status, detail = _detect(site, response, username)

    confidence = Confidence.FIRM
    kind = (site.get("check") or {}).get("type")
    if status == Status.FOUND and site.get("unreliable"):
        confidence = Confidence.TENTATIVE
        detail += " (rule not yet stable)"
    # A rule imported from a third-party database has not been verified here.
    if status == Status.FOUND and site.get("_origin") == "imported":
        confidence = Confidence.TENTATIVE
    # Two independent signals agreeing is a stronger claim.
    if status == Status.FOUND and kind == "combine":
        confidence = Confidence.CONFIRMED

    return Finding(
        kind="username", key=username, source=name, status=status,
        url=url if status == Status.FOUND else "",
        confidence=confidence,
        note=detail,
        evidence={
            "http_status": response.status_code,
            "elapsed_ms": response.elapsed_ms,
            "final_url": response.url,
            "from_cache": response.from_cache,
            "request_url": request_url,
            "origin": site.get("_origin", "curated"),
        },
    )


# -- public API ----------------------------------------------------------

def track(
    client: HttpClient,
    username: str,
    *,
    sites: list[dict] | None = None,
    only: set[str] | None = None,
    exclude: set[str] | None = None,
    concurrency: int | None = None,
    timeout: float | None = None,
    top: int | None = None,
    include_imported: bool = False,
    on_total=None,
    on_done=None,
) -> Report:
    username = username.strip()
    report = Report(query=username, module="username", meta={"geo_disclaimer": False})

    if not username:
        report.add(Finding(
            kind="username", key=username, source="validation", status=Status.ERROR,
            note="empty username",
        ))
        return report

    all_sites = sites if sites is not None else load_sites(
        include_imported=include_imported)

    selected = []
    for site in all_sites:
        name = site.get("name", "").lower()
        tags = set(site.get("tags") or [])
        if only and not (name in only or tags & only):
            continue
        if exclude and (name in exclude or tags & exclude):
            continue
        selected.append(site)

    # Highest-traffic first; curated rules stay at the front (rank 0).
    selected.sort(key=lambda s: (s.get("rank") or 0, s.get("name", "").lower()))
    if top and top > 0:
        selected = selected[:top]

    report.meta["sites_checked"] = len(selected)
    report.meta["sites_total"] = len(all_sites)
    report.meta["sites_imported"] = sum(
        1 for s in selected if s.get("_origin") == "imported")

    if not selected:
        report.add(Finding(
            kind="username", key=username, source="selection", status=Status.ERROR,
            note="no site matched the filter",
        ))
        return report

    workers = concurrency or config.CONCURRENCY
    if on_total:
        on_total(len(selected))

    findings: list[Finding] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_check_site, client, site, username): site
                   for site in selected}
        for future in as_completed(futures):
            site = futures[future]
            try:
                findings.append(future.result())
            except Exception as exc:  # noqa: BLE001 - never kill the whole scan
                findings.append(Finding(
                    kind="username", key=username, source=site.get("name", "?"),
                    status=Status.ERROR, note=f"{type(exc).__name__}: {exc}",
                ))
            if on_done:
                on_done()

    report.extend(findings)
    report.meta["skipped_count"] = sum(
        1 for f in findings if f.status == Status.SKIPPED)
    return report


# -- selftest ------------------------------------------------------------

def selftest(client: HttpClient, sites: list[dict] | None = None,
             concurrency: int | None = None,
             include_imported: bool = False,
             top: int | None = None,
             on_total=None, on_done=None) -> list[Finding]:
    """Verify every rule with a username that must exist and one that must not.

    This is what catches a site changing its error page, before the tool
    repeats a wrong claim in a report. Imported rules are skipped by default:
    there are thousands of them and they go stale quickly.
    """
    all_sites = sites if sites is not None else load_sites(
        include_imported=include_imported)

    checks = []
    for site in all_sites:
        if site.get("disabled"):
            continue
        if not (site.get("username_claimed") and site.get("username_unclaimed")):
            continue
        if site.get("requires_auth"):
            probe = _subst(site.get("api_url") or site.get("url", ""), "probe")
            if not client.has_session_for(probe):
                continue  # no session: untestable, not broken
        checks.append(site)

    checks.sort(key=lambda s: (s.get("rank") or 0, s.get("name", "").lower()))
    if top and top > 0:
        checks = checks[:top]

    workers = concurrency or config.CONCURRENCY
    results: list[Finding] = []
    if on_total:
        on_total(len(checks))

    def run(site: dict) -> tuple[Finding, Finding]:
        claimed = _check_site(client, site, str(site["username_claimed"]))
        unclaimed = _check_site(client, site, str(site["username_unclaimed"]))
        return claimed, unclaimed

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(run, site): site for site in checks}
        for future in as_completed(futures):
            site = futures[future]
            name = site["name"]
            try:
                claimed, unclaimed = future.result()
            except Exception as exc:  # noqa: BLE001
                results.append(Finding(
                    kind="selftest", key=name, source=name, status=Status.ERROR,
                    note=f"exception: {type(exc).__name__}: {exc}",
                ))
                if on_done:
                    on_done()
                continue

            problems = []
            if claimed.status != Status.FOUND:
                problems.append(f"claimed username -> {claimed.status}")
            if unclaimed.status == Status.FOUND:
                problems.append("unclaimed username -> found (false positive)")

            results.append(Finding(
                kind="selftest", key=name, source=name,
                status=Status.ERROR if problems else Status.FOUND,
                note="; ".join(problems) if problems else "rule is valid",
            ))
            if on_done:
                on_done()

    return results
