"""Output renderers.

One Report can be emitted as:
- a coloured table (default, for humans)
- JSON (for pipelines)
- JSONL
- CSV

No renderer adds data that is not present in a Finding.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from typing import Iterable

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__, config
from .models import Confidence, Finding, Report, Status

console = Console(highlight=False)
err_console = Console(stderr=True, highlight=False)

STATUS_BADGE = {
    Status.FOUND: ("found", "bold green"),
    Status.NOT_FOUND: ("not found", "dim"),
    Status.UNKNOWN: ("unknown", "yellow"),
    Status.ERROR: ("error", "bold red"),
    Status.SKIPPED: ("skipped", "dim cyan"),
}

CONF_STYLE = {
    Confidence.CONFIRMED: "bold green",
    Confidence.FIRM: "green",
    Confidence.TENTATIVE: "yellow",
}

STATUS_ORDER = {
    Status.FOUND: 0,
    Status.UNKNOWN: 1,
    Status.ERROR: 2,
    Status.SKIPPED: 3,
    Status.NOT_FOUND: 4,
}

_ACCENT = "cyan"
_RULE = f"[{_ACCENT}]"
_DIM = "[dim]"

# Hand-drawn ghost. Lines are centred at render time, so the source stays
# readable and the silhouette cannot drift out of alignment.
# Hand-drawn ghost: rounded dome, two eye holes, thin mouth, fading torn hem.
# Built from repeated units so the silhouette cannot fall out of alignment.
_BODY = "█" * 22
_EYES = "█████" + "  " + "████████" + "  " + "█████"
_MOUTH = "██████" + " " + "████████" + " " + "██████"
_FADE = "▓" * 22
_HEM = "▓▓▓▓" + "  " + "▓▓▓▓" + "  " + "▓▓▓▓" + "  " + "▓▓▓▓"

BANNER_ART = (
    "▄" + "█" * 14 + "▄",
    "█" * 20,
    _BODY,
    _EYES,
    _EYES,
    _EYES,
    _BODY,
    _MOUTH,
    _BODY,
    _BODY,
    _BODY,
    _FADE,
    _HEM,
)


def _art_text() -> Text:
    """Art with a top-to-bottom colour fade, so it reads as one shape."""
    width = max(len(line) for line in BANNER_ART)
    rows = [line.center(width) for line in BANNER_ART]

    shades = ("bold bright_cyan", "cyan", "cyan", "dark_cyan")
    text = Text()
    for index, row in enumerate(rows):
        position = index / max(1, len(rows) - 1)
        shade = shades[min(len(shades) - 1, int(position * len(shades)))]
        text.append(row, style=shade)
        if index < len(rows) - 1:
            text.append("\n")
    return text


# -- shared chrome -------------------------------------------------------

def banner() -> None:
    """Printed exactly once, at entry."""
    title = Text()
    title.append("G H O S T T R A C K", style=f"bold {_ACCENT}")
    title.append(f"\nv{__version__}", style="dim")

    layout = Table.grid(padding=(0, 2))
    layout.add_column(no_wrap=True)
    layout.add_column(vertical="middle", no_wrap=True)
    layout.add_row(_art_text(), title)

    console.print(Panel(
        layout,
        subtitle="rule-based OSINT · precision over features",
        subtitle_align="right",
        box=box.ROUNDED,
        border_style=_ACCENT,
        padding=(0, 2),
        expand=False,
    ))
    console.print()


def section(module: str, query: str) -> None:
    """Header line above a result table."""
    console.print()
    console.print(Text.assemble(
        ("  ", ""),
        (module.upper(), f"bold {_ACCENT}"),
        ("  ", ""),
        (query, "bold white"),
    ))


def summary(report: Report) -> None:
    """Footer with counts, so the shape of the result is obvious at a glance."""
    counts = report.counts()

    # The username view reports hits only; the rest is noise in that mode.
    if report.module == "username":
        if not counts.get(Status.FOUND):
            console.print()
            return
        ordered = [Status.FOUND]
    else:
        ordered = [s for s in STATUS_ORDER if counts.get(s)]

    line = Text("  ")
    for index, status in enumerate(ordered):
        if index:
            line.append("   ")
        label, style = STATUS_BADGE[status]
        line.append(f"{counts[status]} ", style="bold white")
        line.append(label, style=style)
    if not ordered:
        line.append("no results", style="dim")

    console.print()
    if report.meta.get("geo_disclaimer"):
        console.print(Panel(
            Text(config.GEO_DISCLAIMER, style="yellow"),
            box=box.ROUNDED,
            border_style="yellow",
            padding=(0, 1),
            expand=False,
        ))
    console.print(line)
    console.print()


def _fmt_value(value) -> str:
    if value is None or value == "":
        return "[dim]--[/]"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if value else "[dim]--[/]"
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in value.items()) if value else "[dim]--[/]"
    return str(value)


# -- tables --------------------------------------------------------------

def render_table(report: Report) -> None:
    if report.module == "username":
        _render_username(report)
    else:
        _render_generic(report)
    summary(report)


def _new_table() -> Table:
    return Table(
        show_header=True,
        header_style=f"bold {_ACCENT}",
        box=box.ROUNDED,
        border_style="dim",
        expand=False,
        pad_edge=True,
        show_edge=True,
        leading=0,
        padding=(0, 1),
    )


def _render_username(report: Report) -> None:
    section("username", report.query)

    table = _new_table()
    # URLs are long; let the table use the full terminal width instead of
    # folding a username across two lines.
    table.expand = True
    table.add_column("site", style="white", no_wrap=True)
    table.add_column("status", no_wrap=True)
    table.add_column("confidence", no_wrap=True)
    table.add_column("evidence", overflow="fold", ratio=1)

    rows = [
        finding for finding in sorted(
            report.findings,
            key=lambda f: (STATUS_ORDER.get(f.status, 9), f.source.lower()))
        # Hits only. A miss is not a result.
        if finding.status == Status.FOUND
    ]

    if not rows:
        console.print(Text("  no accounts found", style="dim"))
        return

    for finding in rows:
        label, style = STATUS_BADGE.get(finding.status, ("?", "yellow"))
        detail = finding.url if finding.url else finding.note
        if finding.status == Status.FOUND and finding.note:
            detail = f"{finding.url}  [dim]{finding.note}[/]"
        table.add_row(
            finding.source,
            Text(label, style=style),
            Text(finding.confidence, style=CONF_STYLE.get(finding.confidence, "white")),
            detail,
        )

    console.print(table)

    checked = report.meta.get("sites_checked")
    if checked:
        console.print(Text(f"  {checked} sites checked", style="dim"))


def _render_generic(report: Report) -> None:
    section(report.module, report.query)

    rows = [f for f in report.findings if f.status != Status.NOT_FOUND]
    has_source = any(f.note for f in rows)

    table = _new_table()
    table.add_column("field", style="white", no_wrap=True)
    table.add_column("value", overflow="fold")
    if has_source:
        table.add_column("source", style="dim", max_width=34, overflow="fold")

    for finding in report.findings:
        if finding.status == Status.NOT_FOUND:
            continue
        if finding.status == Status.ERROR:
            row = [finding.source, Text(finding.note or "error", style="bold red")]
            if has_source:
                row.append("")
            table.add_row(*row)
            continue
        if finding.status == Status.SKIPPED:
            row = [finding.source, Text(finding.note or "skipped", style="dim")]
            if has_source:
                row.append("")
            table.add_row(*row)
            continue
        row = [finding.source, _fmt_value(finding.data.get("value", finding.note))]
        if has_source:
            row.append(finding.note)
        table.add_row(*row)

    console.print(table)


# -- machine formats -----------------------------------------------------

def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str)


def render_jsonl(report: Report) -> str:
    lines = []
    for finding in report.findings:
        payload = finding.to_dict()
        payload["query"] = report.query
        payload["module"] = report.module
        lines.append(json.dumps(payload, ensure_ascii=False, default=str))
    return "\n".join(lines)


def render_csv(report: Report) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["module", "query", "source", "status", "confidence",
                     "url", "note", "value", "ts"])
    for finding in report.findings:
        writer.writerow([
            report.module, report.query, finding.source, finding.status,
            finding.confidence, finding.url, finding.note,
            finding.data.get("value", ""), finding.ts,
        ])
    return buffer.getvalue()


FORMATS = ("table", "json", "jsonl", "csv")


def emit(report: Report, fmt: str, out_path: str | None = None) -> None:
    if fmt == "table":
        render_table(report)
        return

    if fmt == "json":
        payload = render_json(report)
    elif fmt == "jsonl":
        payload = render_jsonl(report)
    elif fmt == "csv":
        payload = render_csv(report)
    else:
        raise ValueError(f"unknown format: {fmt}")

    if out_path:
        with open(out_path, "w", encoding="utf-8", newline="") as handle:
            handle.write(payload)
            if not payload.endswith("\n"):
                handle.write("\n")
        err_console.print(f"[green]written[/] {out_path} ({len(payload)} bytes)")
    else:
        sys.stdout.write(payload)
        if not payload.endswith("\n"):
            sys.stdout.write("\n")


def render_findings_list(findings: Iterable[Finding], title: str) -> None:
    """Small summary table, e.g. for broken rules during a selftest."""
    table = _new_table()
    table.add_column("source", no_wrap=True)
    table.add_column("status")
    table.add_column("detail", overflow="fold")
    for finding in findings:
        label, style = STATUS_BADGE.get(finding.status, ("?", "yellow"))
        table.add_row(finding.source, Text(label, style=style), finding.note)
    console.print(title)
    console.print(table)
