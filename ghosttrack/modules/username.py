"""Username availability across social networks (concurrent)."""
from __future__ import annotations

import argparse
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import quote

from ghosttrack.core import http, ui

NAME = "username"
TITLE = "Username Tracker"
HELP = "look for a username on social networks"

# reliable=False: site answers 200 even for missing profiles
SITES: list[dict] = [
    {"name": "Facebook", "url": "https://www.facebook.com/{}", "reliable": False},
    {"name": "Twitter/X", "url": "https://twitter.com/{}", "reliable": False},
    {"name": "Instagram", "url": "https://www.instagram.com/{}/", "reliable": False},
    {"name": "LinkedIn", "url": "https://www.linkedin.com/in/{}", "reliable": False},
    {"name": "GitHub", "url": "https://github.com/{}", "reliable": True},
    {"name": "Pinterest", "url": "https://www.pinterest.com/{}/", "reliable": False},
    {"name": "Tumblr", "url": "https://{}.tumblr.com", "reliable": True},
    {"name": "YouTube", "url": "https://www.youtube.com/@{}", "reliable": True},
    {"name": "SoundCloud", "url": "https://soundcloud.com/{}", "reliable": True},
    {"name": "Snapchat", "url": "https://www.snapchat.com/add/{}", "reliable": False},
    {"name": "TikTok", "url": "https://www.tiktok.com/@{}", "reliable": False},
    {"name": "Behance", "url": "https://www.behance.net/{}", "reliable": True},
    {"name": "Medium", "url": "https://medium.com/@{}", "reliable": False},
    {"name": "Quora", "url": "https://www.quora.com/profile/{}", "reliable": False},
    {"name": "Flickr", "url": "https://www.flickr.com/people/{}", "reliable": True},
    {"name": "Twitch", "url": "https://www.twitch.tv/{}", "reliable": False},
    {"name": "Dribbble", "url": "https://dribbble.com/{}", "reliable": True},
    {"name": "Product Hunt", "url": "https://www.producthunt.com/@{}", "reliable": False},
    {"name": "Telegram", "url": "https://t.me/{}", "reliable": False},
    {"name": "We Heart It", "url": "https://weheartit.com/{}", "reliable": True},
]

_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,50}$")

FOUND, POSSIBLE, NOT_FOUND, UNKNOWN = "found", "possible", "not found", "unknown"


@dataclass
class SiteResult:
    name: str
    url: str
    status: str


def _workers(value: str) -> int:
    return max(1, min(int(value), 50))


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("username")
    parser.add_argument("--all", action="store_true", help="also list sites where it was not found")
    parser.add_argument("--workers", type=_workers, default=12, help="parallel requests, 1-50")


def validate(username: str) -> str:
    username = username.strip().lstrip("@")
    if not _USERNAME_RE.match(username):
        raise ValueError("username may contain only letters, digits, '.', '_' and '-' (max 50)")
    return username


def check_site(site: dict, username: str) -> SiteResult:
    url = site["url"].format(quote(username, safe=""))
    try:
        response = http.get(url, timeout=8)
    except http.HttpError:
        return SiteResult(site["name"], url, UNKNOWN)
    code = response.status_code
    if code == 200:
        return SiteResult(site["name"], url, FOUND if site["reliable"] else POSSIBLE)
    if code in (404, 410):
        return SiteResult(site["name"], url, NOT_FOUND)
    return SiteResult(site["name"], url, UNKNOWN)  # 403/429/999: blocked or rate limited


def check_username(username: str, sites: list[dict] | None = None, workers: int = 12) -> list[SiteResult]:
    sites = sites or SITES
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(lambda s: check_site(s, username), sites))


def render(results: list[SiteResult], show_all: bool = False) -> None:
    ui.header("SHOW INFORMATION USERNAME")
    print()
    colors = {FOUND: ui.Gr, POSSIBLE: ui.Ye, NOT_FOUND: ui.Re, UNKNOWN: ui.Cy}
    marks = {FOUND: "+", POSSIBLE: "?", NOT_FOUND: "-", UNKNOWN: "~"}
    for r in results:
        if r.status in (FOUND, POSSIBLE) or show_all:
            print(f" {ui.Wh}[ {colors[r.status]}{marks[r.status]} {ui.Wh}] {r.name:<13} "
                  f"{colors[r.status]}{r.url if r.status in (FOUND, POSSIBLE) else r.status}{ui.Rs}")
    counts = {s: sum(1 for r in results if r.status == s) for s in (FOUND, POSSIBLE, NOT_FOUND, UNKNOWN)}
    print()
    ui.info(f"found {counts[FOUND]}, possible {counts[POSSIBLE]}, not found {counts[NOT_FOUND]}, "
            f"unknown/blocked {counts[UNKNOWN]}")
    if counts[POSSIBLE]:
        ui.warn("'possible' = site answers 200 even for missing profiles; verify manually.")


def run(args: argparse.Namespace) -> int:
    try:
        username = validate(args.username)
    except ValueError as exc:
        ui.error(str(exc))
        return 1
    ui.info(f"Checking {len(SITES)} sites for '{username}'...")
    render(check_username(username, workers=getattr(args, "workers", 12)), getattr(args, "all", False))
    return 0


def interactive() -> None:
    name = ui.prompt("Enter Username :")
    run(argparse.Namespace(username=name, all=False, workers=12))
