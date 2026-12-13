#!/usr/bin/env python3
# GhostTrack v3 - full rewrite by killukeren.
# Forked from HunxByts/GhostTrack. Full credit to Hunx04.
#
# The filename is kept so `python GhostTR.py` keeps working.
# All logic lives in the `ghosttrack/` package.

import sys

try:
    from ghosttrack._deps import check_or_exit

    check_or_exit()
except ModuleNotFoundError:
    # The package itself is missing: we are not in the project folder.
    sys.stderr.write(
        "\nRun this from the GhostTrack project folder, or install it first:\n"
        "  pip install -e .\n\n"
    )
    raise SystemExit(1)

from ghosttrack.cli import main

if __name__ == "__main__":
    sys.exit(main())
