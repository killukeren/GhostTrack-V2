"""Command line entry point: interactive menu or direct sub-commands."""
from __future__ import annotations

import argparse
import sys

from ghosttrack import __version__
from ghosttrack.core import ui
from ghosttrack.modules import exif_gps, history, ip_tracker, my_ip, phone, username

# Menu order and numbers match the original tool (1-4); new features follow.
MENU = [
    (1, ip_tracker), (2, my_ip), (3, phone), (4, username), (5, exif_gps), (6, history),
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ghosttrack", description="GhostTrack - OSINT location & information toolkit.",
        epilog="Run without a sub-command for the interactive menu. "
               "Use only on targets you are authorised to investigate.")
    parser.add_argument("--version", action="version", version=f"GhostTrack {__version__}")
    sub = parser.add_subparsers(dest="command")
    for _, module in MENU:
        sp = sub.add_parser(module.NAME, help=module.HELP, description=module.HELP)
        module.configure(sp)
        sp.set_defaults(handler=module.run)
    return parser


def interactive_loop() -> int:
    modules = dict(MENU)
    while True:
        ui.clear()
        ui.banner(__version__)
        for num, module in MENU:
            print(f" {ui.Wh}[ {num} ] {ui.Gr}{module.TITLE}")
        print(f" {ui.Wh}[ 0 ] {ui.Gr}Exit")
        try:
            raw = input(f"\n {ui.Wh}[ + ] {ui.Gr}Select Option : {ui.Wh}").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return 0
        if raw == "0":
            return 0
        if not raw.isdigit() or int(raw) not in modules:
            ui.error("Please input a number from the menu")
            input(f"\n {ui.Wh}Press enter to continue")
            continue
        ui.clear()
        ui.run_banner()
        try:
            modules[int(raw)].interactive()
            input(f"\n{ui.Wh}[ {ui.Gr}+ {ui.Wh}] {ui.Gr}Press enter to continue")
        except (KeyboardInterrupt, EOFError):
            print()
            ui.warn("Cancelled")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not getattr(args, "handler", None):
        return interactive_loop()
    try:
        return args.handler(args)
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
