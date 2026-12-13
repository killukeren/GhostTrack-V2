"""GhostTrack command line.

Two modes:
  ghosttrack <module> <target>   direct call, good for scripting
  ghosttrack                     interactive menu, good for manual work
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__, config
from .cache import Cache
from .cookies import inspect as inspect_cookies
from .http import HttpClient
from .models import Report
from .modules import bssid as bssid_mod
from .modules import breach as breach_mod
from .modules import calibrate as calibrate_mod
from .modules import domain as domain_mod
from .modules import email as email_mod
from .modules import google as google_mod
from .modules import ip as ip_mod
from .modules import nik as nik_mod
from .modules import phone as phone_mod
from .modules import pwned as pwned_mod
from .modules import telegram as telegram_mod
from .modules import whatsapp as whatsapp_mod
from .modules import username as username_mod
from .output import FORMATS, banner, console, emit, err_console
from .progress import Loading, anim_enabled, boot


# -- helpers -------------------------------------------------------------

def _make_client(args) -> tuple[HttpClient, Cache | None]:
    cache = None if getattr(args, "no_cache", False) else Cache()
    client = HttpClient(
        cache=cache,
        timeout=getattr(args, "timeout", None),
        proxy=getattr(args, "proxy", None),
        cookies_path=getattr(args, "cookies", None),
    )
    return client, cache


def _finish(report: Report, args) -> int:
    emit(report, getattr(args, "format", "table"), getattr(args, "output", None))
    if report.errors and not report.found:
        return 2
    return 0


def _loading(args, label: str, total: int | None = None) -> Loading:
    return Loading(label, total=total,
                   enabled=anim_enabled(getattr(args, "anim", None)))


# -- subcommands ---------------------------------------------------------

def cmd_ip(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"looking up {args.target}") as load:
        report = ip_mod.lookup(client, args.target)
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_phone(args) -> int:
    client, _ = _make_client(args)

    targets = [args.target] if args.target else []
    if args.batch:
        targets = [
            line.strip()
            for line in Path(args.batch).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
    if not targets:
        err_console.print("[red]no phone number to check[/]")
        return 2

    reports = phone_mod.lookup_batch(client, targets, args.region)
    client.close()

    exit_code = 0
    for report in reports:
        if args.batch and len(reports) > 1 and args.format == "table":
            console.rule(f"[bold]{report.query}[/]")
        exit_code = max(exit_code, _finish(report, args))
    return exit_code


def cmd_user(args) -> int:
    client, _ = _make_client(args)
    only = {t.strip().lower() for t in (args.only or "").split(",") if t.strip()}
    exclude = {t.strip().lower() for t in (args.exclude or "").split(",") if t.strip()}
    with _loading(args, f"scanning {args.target}") as load:
        report = username_mod.track(
            client,
            args.target,
            only=only or None,
            exclude=exclude or None,
            concurrency=args.concurrency,
            top=args.top,
            include_imported=bool(getattr(args, "imported", False)),
            on_total=load.set_total,
            on_done=load.tick,
        )
    client.close()
    return _finish(report, args)


def cmd_google(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"resolving {args.target}") as load:
        report = google_mod.lookup(client, args.target, key=args.key,
                                   origin=args.origin,
                                   details=not getattr(args, "no_details", False),
                                   save_photo=getattr(args, "save_photo", None))
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_bssid(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"locating {args.target}") as load:
        report = bssid_mod.lookup(client, args.target, key=args.key)
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_nik(args) -> int:
    targets = [args.target] if args.target else []
    if args.batch:
        targets = [
            line.strip()
            for line in Path(args.batch).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
    if not targets:
        err_console.print("[red]no NIK to parse[/]")
        return 2

    reports = nik_mod.parse_batch(targets)
    exit_code = 0
    for report in reports:
        if args.batch and len(reports) > 1 and args.format == "table":
            console.rule(f"[bold]{report.query}[/]")
        exit_code = max(exit_code, _finish(report, args))
    return exit_code


def cmd_email(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"checking {args.target}") as load:
        report = email_mod.lookup(client, args.target,
                                  check_gravatar=not args.no_gravatar)
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_domain(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"querying {args.target}") as load:
        report = domain_mod.lookup(client, args.target, certificates=args.cert)
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_selftest(args) -> int:
    client, _ = _make_client(args)
    include_imported = bool(getattr(args, "imported", False))
    sites = username_mod.load_sites(include_imported=include_imported)
    only = {t.strip().lower() for t in (getattr(args, "only", None) or "").split(",") if t.strip()}
    if only:
        sites = [s for s in sites
                 if s["name"].lower() in only or set(s.get("tags") or []) & only]

    load = _loading(args, "verifying rules")
    load.start()
    try:
        results = username_mod.selftest(
            client, sites, concurrency=args.concurrency,
            include_imported=bool(getattr(args, "imported", False)),
            top=getattr(args, "top", None),
            on_total=load.set_total, on_done=load.tick,
        )
    finally:
        load.stop()
    client.close()

    broken = [f for f in results if f.status != username_mod.Status.FOUND]
    if args.format != "table":
        report = Report(query="selftest", module="selftest")
        report.extend(results)
        return _finish(report, args)

    from .output import STATUS_BADGE, section

    section("selftest", f"{len(results)} rules")
    table = Table(show_header=True, header_style="bold cyan", box=box.ROUNDED,
                  border_style="dim", expand=False, pad_edge=True,
                  padding=(0, 1))
    table.add_column("site", no_wrap=True)
    table.add_column("result", no_wrap=True)
    table.add_column("detail", overflow="fold")
    for finding in sorted(results, key=lambda f: (f.status == "found", f.source.lower())):
        ok = finding.status == username_mod.Status.FOUND
        label = Text("ok", style="green") if ok else Text("BROKEN", style="bold red")
        table.add_row(finding.source, label, finding.note)
    console.print(table)

    total, failed = len(results), len(broken)
    passed_text = Text("\n  ")
    passed_text.append(f"{total - failed} ", style="bold green")
    passed_text.append("valid", style="green")
    passed_text.append("   ")
    passed_text.append(f"{failed} ", style="bold red")
    passed_text.append("broken", style="red" if failed else "dim")
    console.print(passed_text)
    console.print()

    if broken:
        console.print(Text(
            "  a broken rule yields false positives or false negatives; "
            "fix it or mark the site disabled", style="dim"))
        console.print()
        return 1
    return 0


def cmd_calibrate(args) -> int:
    from .output import section

    client, _ = _make_client(args)
    only = {t.strip().lower() for t in (getattr(args, "only", None) or "").split(",") if t.strip()}
    sites = username_mod.load_sites()
    if only:
        sites = [s for s in sites
                 if s["name"].lower() in only or set(s.get("tags") or []) & only]

    proposals = calibrate_mod.propose(
        client, sites,
        concurrency=args.concurrency or 12,
        include_disabled=bool(getattr(args, "include_disabled", False)),
    )
    client.close()

    order = {"status_code": 0, "response_url": 1, "message": 2, "title": 3,
             "disabled": 4, "error": 5, "missing-fixtures": 6}
    proposals.sort(key=lambda p: (order.get(p["verdict"], 9), p["name"].lower()))

    section("calibrate", f"{len(proposals)} sites probed")
    by_name = {s["name"]: s for s in sites}
    for proposal in proposals:
        site = by_name.get(proposal["name"], {"name": proposal["name"], "url": ""})
        console.print(f"\n[bold cyan]# {proposal['verdict']}[/] - {proposal.get('detail', '')}")
        console.print(calibrate_mod.to_yaml_block(site, proposal), markup=False)

    counts: dict[str, int] = {}
    for proposal in proposals:
        counts[proposal["verdict"]] = counts.get(proposal["verdict"], 0) + 1

    line = Text("\n  ")
    for index, (verdict, count) in enumerate(sorted(counts.items())):
        if index:
            line.append("   ")
        line.append(f"{count} ", style="bold white")
        line.append(verdict, style="cyan" if verdict != "disabled" else "dim")
    console.print(line)
    console.print(Text("paste a block into data/sites.yaml, then run "
                       "`ghosttrack selftest` again", style="dim"))
    return 0


def cmd_cache(args) -> int:
    cache = Cache()
    if args.purge:
        removed = cache.purge()
        console.print(f"[green]purged[/] {removed} cache entries")
        return 0
    for key, value in cache.stats().items():
        console.print(f"[bold]{key}[/]: {value}")
    return 0


def cmd_cookies(args) -> int:
    report = inspect_cookies(args.path)
    return _finish(report, args)


def cmd_pwned(args) -> int:
    password = getattr(args, "password", None)
    digest = getattr(args, "hash", None)

    if not password and not digest:
        try:
            password = getpass.getpass("password (hidden) > ")
        except (EOFError, KeyboardInterrupt):
            err_console.print("\n[red]cancelled[/]")
            return 130
    if not password and not digest:
        err_console.print("[red]no password supplied[/]")
        return 2

    client, _ = _make_client(args)
    with _loading(args, "checking password"):
        report = pwned_mod.lookup(client, password, digest)
    client.close()
    return _finish(report, args)


def cmd_breach(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"checking {args.target}") as load:
        report = breach_mod.lookup(client, args.target, kind=args.type,
                                   hibp_key=getattr(args, "hibp_key", None))
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_telegram(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"resolving @{args.target}") as load:
        report = telegram_mod.lookup(client, args.target)
        load.tick()
    client.close()
    return _finish(report, args)


def cmd_whatsapp(args) -> int:
    client, _ = _make_client(args)
    with _loading(args, f"checking {args.target}") as load:
        report = whatsapp_mod.lookup(client, args.target)
        load.tick()
    client.close()
    return _finish(report, args)


# -- interactive ---------------------------------------------------------

_MENU = (
    ("1", "IP lookup", "ip"),
    ("2", "My public IP", "myip"),
    ("3", "Phone number", "phone"),
    ("4", "Username", "user"),
    ("5", "Email", "email"),
    ("6", "Domain", "domain"),
    ("7", "Rule selftest", "selftest"),
    ("8", "NIK parser", "nik"),
    ("9", "BSSID lookup", "bssid"),
    ("10", "Google account", "google"),
    ("11", "Breach check", "breach"),
    ("12", "Pwned password", "pwned"),
    ("13", "Telegram", "telegram"),
    ("14", "WhatsApp", "whatsapp"),
    ("0", "Quit", "exit"),
)

_PROMPTS = {
    "ip": "target IP",
    "phone": "number (e.g. +628123456789)",
    "user": "username",
    "email": "email address",
    "domain": "domain name",
    "nik": "16-digit NIK",
    "bssid": "Wi-Fi MAC (aa:bb:cc:dd:ee:ff)",
    "google": "email address",
    "breach": "email, domain or username",
    "pwned": "password (hidden)",
    "telegram": "username (without @)",
    "whatsapp": "phone number or invite link",
}


def _menu_panel() -> Panel:
    """Two-column numbered menu inside a rounded box."""
    grid = Table.grid(padding=(0, 3))
    grid.add_column(justify="right", no_wrap=True)   # number
    grid.add_column(no_wrap=True)                    # label
    grid.add_column(justify="right", no_wrap=True)   # number
    grid.add_column(no_wrap=True)                    # label

    entries = list(_MENU)
    half = (len(entries) + 1) // 2
    left, right = entries[:half], entries[half:]
    for index in range(half):
        row = []
        for column in (left, right):
            if index < len(column):
                key, label, action = column[index]
                style = "dim red" if action == "exit" else "bold cyan"
                row.extend([Text(key, style=style), Text(label)])
            else:
                row.extend([Text(""), Text("")])
        grid.add_row(*row)

    return Panel(
        grid,
        title="[bold cyan]menu[/]",
        title_align="left",
        box=box.ROUNDED,
        border_style="cyan",
        padding=(0, 2),
        expand=False,
    )


def _ready_line(client: HttpClient) -> Text:
    """One line telling whether the credential-gated modules can run."""
    from . import config

    parts = Text("  ")

    domains = getattr(client, "_cookie_domains", set())
    parts.append("cookies: ", style="dim")
    if domains:
        parts.append(f"{len(domains)} domain(s)", style="green")
    else:
        parts.append("none", style="yellow")

    for service, label in (("photos", "google"), ("geolocation", "bssid")):
        parts.append("   ", style="")
        parts.append(f"{label} key: ", style="dim")
        key, _ = config.key_for(service)
        if key or (service == "geolocation" and config.GOOGLE_KEY):
            parts.append("set", style="green")
        else:
            parts.append("missing", style="dim")

    return parts


def interactive(args) -> int:
    # The banner is printed once by main(); do not repeat it here.
    client, _ = _make_client(args)
    try:
        while True:
            console.print(_menu_panel())
            console.print(_ready_line(client))
            try:
                choice = console.input("[bold cyan]select >[/] ").strip()
            except (EOFError, KeyboardInterrupt):
                console.print("[dim]bye[/]")
                return 0

            action = next((a for k, _, a in _MENU if k == choice), None)
            if action is None:
                console.print("[red]no such option[/]")
                continue
            if action == "exit":
                return 0

            try:
                if action == "myip":
                    emit(ip_mod.lookup(client, _public_ip(client)), args.format)
                elif action == "selftest":
                    cmd_selftest(args)
                elif action == "pwned":
                    try:
                        secret = getpass.getpass("password (hidden) > ")
                    except (EOFError, KeyboardInterrupt):
                        console.print("\n[dim]cancelled[/]")
                        continue
                    if secret:
                        with _loading(args, "checking password"):
                            emit(pwned_mod.lookup(client, secret), args.format)
                else:
                    target = console.input(
                        f"[bold cyan]{_PROMPTS[action]} >[/] ").strip()
                    if target:
                        if action == "google":
                            client = _ensure_cookies(args, client)
                            _ensure_key(args, "photos")
                        elif action == "bssid":
                            _ensure_key(args, "geolocation")
                        _dispatch(action, target, client, args)
            except KeyboardInterrupt:
                console.print("\n[dim]cancelled[/]")
    finally:
        client.close()


def _dispatch(action: str, target: str, client: HttpClient, args) -> None:
    """Run one menu action.

    The report is built first and printed after the spinner stops; printing
    while the animation is still repainting would overwrite the table.
    """
    if action == "phone":
        report = phone_mod.lookup(client, target, None)
    elif action == "nik":
        report = nik_mod.parse(target)
    elif action == "user":
        with _loading(args, target) as load:
            report = username_mod.track(client, target,
                                        on_total=load.set_total,
                                        on_done=load.tick)
    elif action == "ip":
        with _loading(args, target):
            report = ip_mod.lookup(client, target)
    elif action == "email":
        with _loading(args, target):
            report = email_mod.lookup(client, target)
    elif action == "domain":
        with _loading(args, target):
            report = domain_mod.lookup(client, target)
    elif action == "bssid":
        with _loading(args, target):
            report = bssid_mod.lookup(client, target,
                                      key=getattr(args, "key", None))
    elif action == "google":
        with _loading(args, target):
            report = google_mod.lookup(client, target,
                                       key=getattr(args, "key", None),
                                       origin=getattr(args, "origin", None))
    elif action == "breach":
        with _loading(args, target):
            report = breach_mod.lookup(client, target,
                                       hibp_key=getattr(args, "hibp_key", None))
    elif action == "telegram":
        with _loading(args, f"@{target}"):
            report = telegram_mod.lookup(client, target)
    elif action == "whatsapp":
        with _loading(args, target):
            report = whatsapp_mod.lookup(client, target)
    else:
        return

    emit(report, args.format)


def _public_ip(client: HttpClient) -> str:
    for url in ("{scheme}://" "api64" ".ipify" ".org/",
                "{scheme}://" "ifconfig" ".me/ip"):
        response = client.get(url.format(scheme="https"))
        if response.ok and response.status_code == 200 and response.text.strip():
            return response.text.strip()
    raise RuntimeError("could not determine the public IP")


# -- guided credentials in the menu --------------------------------------

def _prompt(label: str) -> str:
    """Ask for one optional value. Empty or interrupt means 'skip'."""
    try:
        return console.input(f"[bold cyan]{label} >[/] ").strip()
    except (EOFError, KeyboardInterrupt):
        console.print()
        return ""


def _ensure_cookies(args, client: HttpClient) -> HttpClient:
    """Prompt for a cookie file when the client has no session loaded."""
    if getattr(client, "_cookie_domains", set()):
        return client

    console.print("[dim]  export with the \"Get cookies.txt LOCALLY\" browser "
                  "extension, from a google.com tab[/]")
    path = _prompt("cookie file (Netscape), blank to skip")
    if not path:
        return client
    if not Path(path).exists():
        console.print(f"[red]no such file[/]: {path}")
        return client

    client.close()
    args.cookies = path
    fresh, _ = _make_client(args)
    return fresh


def _ensure_key(args, service: str) -> None:
    """Prompt for an API key when neither a flag nor the key file has one."""
    from . import config

    if getattr(args, "key", None):
        return
    key, origin = config.key_for(service)
    if key:
        return

    entered = _prompt(f"{service} API key, blank to skip")
    if not entered:
        return
    args.key = entered
    if origin and not getattr(args, "origin", None):
        args.origin = origin


# -- parser --------------------------------------------------------------

def _common_options() -> argparse.ArgumentParser:
    """Global options accepted before OR after the subcommand.

    `default=SUPPRESS` keeps a subparser copy from overwriting a value that
    was already set earlier. Defaults are filled in after parsing.
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-f", "--format", choices=FORMATS, default=argparse.SUPPRESS,
                        help="output format: table, json, jsonl, csv (default: table)")
    parser.add_argument("-o", "--output", metavar="FILE", default=argparse.SUPPRESS,
                        help="write the result to a file instead of stdout")
    parser.add_argument("--no-cache", action="store_true", default=argparse.SUPPRESS,
                        help="bypass the response cache")
    parser.add_argument("--timeout", type=float, default=argparse.SUPPRESS,
                        help=f"per-request timeout in seconds (default {config.TIMEOUT})")
    parser.add_argument("--proxy", default=argparse.SUPPRESS,
                        help="http(s) proxy, e.g. http://127.0.0.1:8080")
    parser.add_argument("--cookies", metavar="FILE", default=argparse.SUPPRESS,
                        help="Netscape cookie file for sites that require a login")
    parser.add_argument("--concurrency", type=int, default=argparse.SUPPRESS,
                        help=f"worker threads (default {config.CONCURRENCY})")
    animation = parser.add_mutually_exclusive_group()
    animation.add_argument("--anim", dest="anim", action="store_true",
                           default=argparse.SUPPRESS,
                           help="force the ASCII loading animation on")
    animation.add_argument("--no-anim", dest="anim", action="store_false",
                           default=argparse.SUPPRESS,
                           help="disable the loading animation")
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_options()
    parser = argparse.ArgumentParser(
        prog="ghosttrack",
        description="GhostTrack v3 - rule-based OSINT. Precision over features.",
        epilog="With no subcommand, an interactive menu opens.",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"ghosttrack {__version__}")

    sub = parser.add_subparsers(dest="module")

    p = sub.add_parser("ip", help="IP address details", parents=[common])
    p.add_argument("target", help="IPv4 or IPv6 address")
    p.set_defaults(func=cmd_ip)

    p = sub.add_parser("phone", help="phone number details", parents=[common])
    p.add_argument("target", nargs="?", help="phone number, e.g. +628123456789")
    p.add_argument("--region", default=None, help="default country code, e.g. ID")
    p.add_argument("--batch", metavar="FILE", help="read a list of numbers from a file")
    p.set_defaults(func=cmd_phone)

    p = sub.add_parser("user", help="search a username across sites", parents=[common])
    p.add_argument("target", help="username")
    p.add_argument("--only", default=None,
                   help="limit to site names or tags, comma separated")
    p.add_argument("--exclude", default=None, help="exclude site names or tags")
    p.add_argument("--top", type=int, default=300,
                   help="check only the N highest-traffic sites (0 = all, "
                        "default 300)")
    p.add_argument("--imported", action="store_true",
                   help="also use the imported Maigret rules (unverified)")
    p.set_defaults(func=cmd_user)

    p = sub.add_parser("email", help="email address details", parents=[common])
    p.add_argument("target", help="email address")
    p.add_argument("--no-gravatar", action="store_true", help="skip the Gravatar check")
    p.set_defaults(func=cmd_email)

    p = sub.add_parser("nik", help="parse an Indonesian NIK (offline)", parents=[common])
    p.add_argument("target", nargs="?", help="16-digit NIK")
    p.add_argument("--batch", metavar="FILE", help="read a list of NIKs from a file")
    p.set_defaults(func=cmd_nik)

    p = sub.add_parser("bssid",
                       help="locate a Wi-Fi access point (needs a Google API key)",
                       parents=[common])
    p.add_argument("target", help="access point MAC, e.g. aa:bb:cc:dd:ee:ff")
    p.add_argument("--key", default=None,
                   help="Google Geolocation API key (or GHOSTTRACK_GOOGLE_KEY)")
    p.set_defaults(func=cmd_bssid)

    p = sub.add_parser("google",
                       help="resolve an email to a Google account (GHunt technique)",
                       parents=[common])
    p.add_argument("target", help="email address")
    p.add_argument("--key", default=None,
                   help="Google API key bound to --origin")
    p.add_argument("--origin", default=None,
                   help="origin the key is bound to (default https://photos.google.com)")
    p.add_argument("--no-details", action="store_true",
                   help="only fetch the Gaia ID, skip name, photo and reachability")
    p.add_argument("--save-photo", metavar="PATH", default=None,
                   help="download the profile picture to this file or folder")
    p.set_defaults(func=cmd_google)

    p = sub.add_parser("domain", help="domain details (RDAP + DNS)", parents=[common])
    p.add_argument("target", help="domain name")
    p.add_argument("--cert", action="store_true",
                   help="collect subdomains from certificate transparency")
    p.set_defaults(func=cmd_domain)

    p = sub.add_parser("selftest", help="re-verify the site rules", parents=[common])
    p.add_argument("--only", default=None,
                   help="limit to site names or tags, comma separated")
    p.add_argument("--imported", action="store_true",
                   help="also test the imported Maigret rules")
    p.add_argument("--top", type=int, default=0,
                   help="test only the N highest-traffic sites (0 = all)")
    p.set_defaults(func=cmd_selftest)

    p = sub.add_parser("calibrate",
                       help="propose rule fixes from observed responses",
                       parents=[common])
    p.add_argument("--only", default=None,
                   help="limit to site names or tags, comma separated")
    p.add_argument("--include-disabled", action="store_true",
                   help="also probe disabled sites, looking for new rules")
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("cache", help="inspect or clear the cache", parents=[common])
    p.add_argument("--purge", action="store_true")
    p.set_defaults(func=cmd_cache)

    p = sub.add_parser("cookies",
                       help="check a Netscape cookie file (values stay hidden)",
                       parents=[common])
    p.add_argument("path", help="cookie file exported from the browser")
    p.set_defaults(func=cmd_cookies)

    p = sub.add_parser("breach",
                       help="check breach and infostealer exposure",
                       parents=[common])
    p.add_argument("target", help="email, domain, or username")
    p.add_argument("--type", default=None, choices=["email", "domain", "username"],
                   help="override target type detection")
    p.add_argument("--hibp-key", default=None,
                   help="HIBP API key (or breach.hibp in data/keys.yaml)")
    p.set_defaults(func=cmd_breach)

    p = sub.add_parser("pwned",
                       help="check a password against Pwned Passwords (no key)",
                       parents=[common])
    p.add_argument("--password", default=None,
                   help="password value; prefer the hidden prompt")
    p.add_argument("--hash", default=None,
                   help="pre-computed SHA-1 hash instead of a password")
    p.set_defaults(func=cmd_pwned)

    p = sub.add_parser("telegram",
                       help="public Telegram profile (no login)", parents=[common])
    p.add_argument("target", help="username without the @")
    p.set_defaults(func=cmd_telegram)

    p = sub.add_parser("whatsapp",
                       help="WhatsApp invite group or number (public only)",
                       parents=[common])
    p.add_argument("target", help="phone number or chat.whatsapp.com invite link")
    p.set_defaults(func=cmd_whatsapp)

    return parser


_DEFAULTS = {
    "format": "table",
    "output": None,
    "no_cache": False,
    "timeout": None,
    "proxy": None,
    "cookies": None,
    "concurrency": None,
    "anim": None,
}


def _fill_defaults(args) -> None:
    for key, value in _DEFAULTS.items():
        if not hasattr(args, key):
            setattr(args, key, value)


def main(argv: list[str] | None = None) -> int:
    # Windows consoles default to cp1252/cp437; without this, box drawing and
    # accents render as garbage.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass

    parser = build_parser()
    args = parser.parse_args(argv)
    _fill_defaults(args)

    if getattr(args, "module", None) is None:
        if anim_enabled(args.anim):
            boot()
        banner()
        return interactive(args)

    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        err_console.print("\n[red]cancelled[/]")
        return 130
    except FileNotFoundError as exc:
        err_console.print(f"[red]{exc}[/]")
        return 2


if __name__ == "__main__":
    sys.exit(main())
