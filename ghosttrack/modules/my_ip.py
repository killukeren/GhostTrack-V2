"""Show the public IP address of this machine."""
from __future__ import annotations

import argparse

from ghosttrack.core import ui
from ghosttrack.services import geoip

NAME = "myip"
TITLE = "Show Your IP"
HELP = "show your public IP address"


def configure(parser: argparse.ArgumentParser) -> None:
    pass


def run(args: argparse.Namespace | None = None) -> int:
    try:
        ip = geoip.public_ip()
    except geoip.GeoError as exc:
        ui.error(str(exc))
        return 1
    ui.header("SHOW INFORMATION YOUR IP")
    print()
    ui.ok(f"Your IP Address : {ui.Gr}{ip}")
    return 0


def interactive() -> None:
    run()
