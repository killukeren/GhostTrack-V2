"""Show recent lookups."""
from __future__ import annotations

import argparse

from ghosttrack.core import ui
from ghosttrack.services import export

NAME = "history"
TITLE = "History"
HELP = "show recent lookups"


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-n", type=int, default=20, help="number of entries")
    parser.add_argument("--clear", action="store_true", help="delete the saved history")


def run(args: argparse.Namespace) -> int:
    if getattr(args, "clear", False):
        ui.ok(f"History cleared ({export.clear_history()} entries removed)")
        return 0
    entries = export.read_history(getattr(args, "n", 20))
    ui.header("RECENT LOOKUPS")
    print()
    if not entries:
        ui.info("No history yet.")
    for e in entries:
        print(f" {ui.Wh}{ui.sanitize(e.get('ts', ''))}  [{ui.sanitize(e.get('type', '?')):<4}] "
              f"{ui.Gr}{ui.sanitize(e.get('query', ''))} "
              f"{ui.Wh}-> {ui.sanitize(e.get('summary', ''))}{ui.Rs}")
    return 0


def interactive() -> None:
    run(argparse.Namespace(n=20))
