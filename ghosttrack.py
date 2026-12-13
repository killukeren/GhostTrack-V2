#!/usr/bin/env python3
"""Entry point: `python ghosttrack.py ...`

All logic lives in the `ghosttrack/` package. This file is only a gate plus
the dependency check.
"""

import sys

try:
    from ghosttrack._deps import check_or_exit

    check_or_exit()
except ModuleNotFoundError:
    sys.stderr.write(
        "\nRun this from the GhostTrack project folder, or install it first:\n"
        "  pip install -e .\n\n"
    )
    raise SystemExit(1)

from ghosttrack.cli import main

if __name__ == "__main__":
    sys.exit(main())
