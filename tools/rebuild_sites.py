"""One-off: merge `calibrate` proposals into data/sites.yaml.

Kept out of the package because it is a maintenance operation on the data
file, not something needed at runtime.

    python ghosttrack calibrate > calib.txt
    python tools/rebuild_sites.py
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SITES = ROOT / "data" / "sites.yaml"
CALIB = ROOT / "calib.txt"

VERDICT_RE = re.compile(
    r"^# (status_code|response_url|message|title|disabled|error|missing-fixtures)\b\s*(.*)$")
NAME_RE = re.compile(r"^  - name: (.+)$")
CODE_RE = re.compile(r"^    check: \{ type: status_code, found_codes: (\[[^\]]*\]) \}$")
ATTR_RE = re.compile(
    r"^      (not_found_urls|not_found_msgs|must_contain): (\[.*\])$")


def _read_calib() -> str:
    raw = CALIB.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "utf-8"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def parse_proposals() -> dict[str, dict]:
    proposals: dict[str, dict] = {}
    current = None
    for raw_line in _read_calib().splitlines():
        verdict_match = VERDICT_RE.match(raw_line)
        if verdict_match:
            current = {
                "verdict": verdict_match.group(1),
                # Older runs wrote a dash that the console mangled.
                "detail": verdict_match.group(2).lstrip("\ufffd\u2014 -").strip(),
            }
            continue

        name_match = NAME_RE.match(raw_line)
        if name_match and current is not None:
            current["name"] = name_match.group(1).strip()
            if current["verdict"] not in ("error", "missing-fixtures"):
                proposals[current["name"]] = current
            continue

        if current is None:
            continue

        code_match = CODE_RE.match(raw_line)
        if code_match:
            try:
                current["found_codes"] = ast.literal_eval(code_match.group(1))
            except (ValueError, SyntaxError):
                pass
            continue

        attr_match = ATTR_RE.match(raw_line)
        if attr_match:
            try:
                current[attr_match.group(1)] = ast.literal_eval(attr_match.group(2))
            except (ValueError, SyntaxError):
                pass
    return proposals


def _emit_check(lines: list[str], check: dict) -> None:
    kind = check.get("type", "status_code")
    if kind == "status_code":
        codes = check.get("found_codes") or [200]
        lines.append(f"    check: {{ type: status_code, found_codes: {codes} }}")
        return

    lines.append("    check:")
    lines.append(f"      type: {kind}")
    for key in ("not_found_msgs", "found_msgs", "not_found_urls",
                "must_contain", "json_pointer", "found_values"):
        if check.get(key):
            lines.append(f"      {key}: {check[key]!r}")
    if check.get("absent_means_not_found"):
        lines.append("      absent_means_not_found: true")

    if kind == "combine" and check.get("signals"):
        lines.append("      signals:")
        for signal in check["signals"]:
            lines.append(f"        - type: {signal.get('type', 'status_code')}")
            for key, value in signal.items():
                if key != "type" and value:
                    lines.append(f"          {key}: {value!r}")


def emit_site(site: dict, proposal: dict | None) -> list[str]:
    lines = [f"  - name: {site['name']}", f"    url: {site['url']}"]
    if site.get("api_url"):
        lines.append(f"    api_url: {site['api_url']}")
    if site.get("tags"):
        lines.append(f"    tags: [{', '.join(site['tags'])}]")
    if site.get("regex_check"):
        lines.append(f"    regex_check: {site['regex_check']!r}")

    verdict = proposal["verdict"] if proposal else None

    if verdict == "disabled":
        lines.append("    disabled: true")
        lines.append(f"    disabled_reason: {proposal['detail']!r}")
    elif verdict == "status_code":
        codes = proposal.get("found_codes") or [200]
        lines.append(f"    check: {{ type: status_code, found_codes: {codes} }}")
    elif verdict == "response_url":
        lines.append("    check:")
        lines.append("      type: response_url")
        lines.append(f"      not_found_urls: {proposal['not_found_urls']!r}")
    elif verdict == "message":
        lines.append("    check:")
        lines.append("      type: message")
        lines.append(f"      not_found_msgs: {proposal['not_found_msgs']!r}")
    elif verdict == "title":
        _emit_check(lines, proposal["check"])
    elif site.get("disabled"):
        lines.append("    disabled: true")
        reason = site.get("disabled_reason") or "requires a login / unreliable"
        lines.append(f"    disabled_reason: {reason!r}")
    elif site.get("check"):
        _emit_check(lines, site["check"])
    else:
        lines.append("    disabled: true")
        lines.append("    disabled_reason: 'no rule available'")

    if site.get("unreliable"):
        lines.append("    unreliable: true")
    if site.get("requires_auth"):
        lines.append("    requires_auth: true")
    for key in ("method", "payload", "headers", "json_body"):
        if site.get(key):
            lines.append(f"    {key}: {site[key]!r}")
    if site.get("username_claimed"):
        lines.append(f"    username_claimed: {site['username_claimed']}")
    if site.get("username_unclaimed"):
        lines.append(f"    username_unclaimed: {site['username_unclaimed']}")
    return lines


def main() -> None:
    original = SITES.read_text(encoding="utf-8")
    header = original.partition("\nsites:\n")[0]
    sites = yaml.safe_load(original)["sites"]
    proposals = parse_proposals()

    body: list[str] = []
    changed = 0
    for site in sites:
        proposal = proposals.get(site["name"])
        if proposal:
            changed += 1
        body.append("\n".join(emit_site(site, proposal)))
        body.append("")

    SITES.write_text(header + "\nsites:\n\n" + "\n".join(body).rstrip() + "\n",
                     encoding="utf-8")
    print(f"updated: {changed} sites from calibrate proposals")
    print(f"total sites: {len(sites)}")


if __name__ == "__main__":
    main()
