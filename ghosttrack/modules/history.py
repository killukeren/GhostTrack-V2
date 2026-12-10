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


def run(args: argparse.Namespace) -> int:
    entries = export.read_history(getattr(args, "n", 20))
    ui.header("RECENT LOOKUPS")
    print()
    if not entries:
        ui.info("No history yet.")
    for e in entries:
        print(f" {ui.Wh}{e.get('ts', '')}  [{e.get('type', '?'):<4}] {ui.Gr}{e.get('query', '')} "
              f"{ui.Wh}-> {e.get('summary', '')}{ui.Rs}")
    return 0


def interactive() -> None:
    run(argparse.Namespace(n=20))
