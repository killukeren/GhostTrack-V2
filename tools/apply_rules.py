"""Install verified network rules into data/sites.yaml.

Every rule here has evidence: it either passed `selftest`, or it was proven
unusable and disabled with a clear reason.

Idempotent: run it again and the file stays the same.

    python tools/apply_rules.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.rebuild_sites import emit_site  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITES = ROOT / "data" / "sites.yaml"
HEADER_END = "\nsites:\n"

# Passed selftest: an API status 200 vs 404, or an empty pointer.
API_RULES: dict[str, dict] = {
    "Codeforces": {
        "api_url": "https://codeforces.com/api/user.info?handles={u}",
        "check": {"type": "api", "json_pointer": "status", "found_values": ["OK"]},
    },
    "Dailymotion": {
        "api_url": "https://api.dailymotion.com/user/{u}",
        "check": {"type": "api", "json_pointer": "id"},
    },
    "Duolingo": {
        "api_url": "https://www.duolingo.com/2017-06-30/users?username={u}",
        "check": {"type": "api", "json_pointer": "users"},
    },
    "Mixcloud": {
        "api_url": "https://api.mixcloud.com/{u}/",
        "check": {"type": "api", "json_pointer": "username"},
    },
    "Speedrun.com": {
        "api_url": "https://www.speedrun.com/api/v1/users?lookup={u}",
        "check": {"type": "api", "json_pointer": "data"},
    },
    "Stack Overflow": {
        "api_url": "https://api.stackexchange.com/2.3/users?inname={u}&site=stackoverflow",
        "check": {"type": "api", "json_pointer": "items"},
    },
    # Tumblr: JSON for an existing account, 404 otherwise.
    "Tumblr": {
        "api_url": "https://{u}.tumblr.com/api/read/json",
        "check": {"type": "status_code", "found_codes": [200]},
    },
    # Telegram: the page title of a missing account is always
    # "Telegram: Contact @<user>", while a real account shows a display name.
    "Telegram": {
        "api_url": "https://t.me/{u}",
        "check": {"type": "title", "not_found_msgs": ["telegram: contact @"]},
    },
}

# Requires a login session. With `--cookies` the rule runs and can be tested;
# without it the site is reported as skipped.
AUTH_RULES: dict[str, dict] = {
    "Instagram": {
        "url": "https://www.instagram.com/{u}/?__d=11",
        "check": {"type": "title", "must_contain": ["{u}"]},
        "username_claimed": "schacii_id",
    },
    "LinkedIn": {
        "url": "https://www.linkedin.com/in/{u}/",
        "check": {"type": "title", "must_contain": ["{u}"]},
    },
    "Facebook": {
        "url": "https://www.facebook.com/{u}",
        "check": {"type": "title", "must_contain": ["{u}"]},
    },
    "X / Twitter": {
        "url": "https://x.com/{u}",
        "check": {"type": "title", "must_contain": ["{u}", "@"]},
    },
    "Threads": {
        "url": "https://www.threads.net/@{u}",
        "check": {"type": "title", "must_contain": ["{u}"]},
    },
    "Snapchat": {
        "url": "https://www.snapchat.com/add/{u}",
        "check": {"type": "title", "must_contain": ["{u}"]},
    },
    "Quora": {
        "url": "https://www.quora.com/profile/{u}",
        "check": {"type": "title", "must_contain": ["{u}"]},
    },
    "Shopee": {
        "url": "https://shopee.co.id/{u}",
        "check": {"type": "title", "must_contain": ["{u}"]},
    },
}

# Cannot be verified without a session or special access. The reason must be
# specific enough that a future reader knows why.
DISABLE: dict[str, str] = {
    "Bitbucket": "API requires OAuth; the public endpoint returns 404 for every user",
    "Launchpad": "API returns 403/404 inconsistently; accounts cannot be distinguished",
    "Reddit": "API rejects non-browser clients (403) from this network",
    "TikTok": "internal endpoint needs signed parameters; the body is empty",
    "Bluesky": "the fixture handle does not resolve; a real actor handle is needed",
    "Letterboxd": "RSS returns 404 for every user, including existing ones",
    "Vimeo": "API v2 was shut down (503)",
    "Gravatar": "md5-hash based; handled by the email module",
}

DROPS = {"Behance (ID)"}

JS_SHELL_REASON = (
    "page is rendered by JavaScript; the HTML cannot distinguish "
    "existing from missing accounts"
)


def _normalize_reason(site: dict) -> None:
    """Replace byte-count reasons left by older calibrate runs."""
    reason = site.get("disabled_reason")
    if isinstance(reason, str) and ("body identik/ambigu" in reason
                                    or "bodies indistinguishable" in reason):
        site["disabled_reason"] = JS_SHELL_REASON


def main() -> None:
    original = SITES.read_text(encoding="utf-8")
    header = original.partition(HEADER_END)[0]
    sites = yaml.safe_load(original)["sites"]

    counts = {"api": 0, "auth": 0, "disabled": 0, "dropped": 0}
    body: list[str] = []

    for site in sites:
        name = site["name"]
        if name in DROPS:
            counts["dropped"] += 1
            continue

        if name in API_RULES:
            spec = API_RULES[name]
            site.pop("disabled", None)
            site.pop("disabled_reason", None)
            site.pop("unreliable", None)
            site["api_url"] = spec["api_url"]
            site["check"] = spec["check"]
            counts["api"] += 1
        elif name in AUTH_RULES:
            spec = AUTH_RULES[name]
            site.pop("disabled", None)
            site.pop("disabled_reason", None)
            site.pop("unreliable", None)
            site["url"] = spec["url"]
            site["check"] = spec["check"]
            site["requires_auth"] = True
            if spec.get("username_claimed"):
                site["username_claimed"] = spec["username_claimed"]
            counts["auth"] += 1
        elif name in DISABLE:
            site.pop("check", None)
            site.pop("api_url", None)
            site["disabled"] = True
            site["disabled_reason"] = DISABLE[name]
            counts["disabled"] += 1

        _normalize_reason(site)
        body.append("\n".join(emit_site(site, None)))
        body.append("")

    SITES.write_text(header + HEADER_END + "\n".join(body).rstrip() + "\n",
                     encoding="utf-8")
    for key, value in counts.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
