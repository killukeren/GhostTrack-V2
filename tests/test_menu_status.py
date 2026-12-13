"""Interactive menu: the credential readiness line, and the banner.

The menu has to say whether the credential-gated modules can actually run,
otherwise a user presses "10" and only learns afterwards that it cannot work.
"""

import io

from rich.console import Console

from ghosttrack import config, output
from ghosttrack.cli import _ready_line
from ghosttrack.http import HttpClient


def test_banner_art_is_intact():
    lines = output.BANNER_ART
    assert len(lines) == 13
    assert lines[0].startswith("▄")
    assert lines[3].count("  ") == 2          # two eye gaps
    assert lines[-2].startswith("▓")          # the fade begins one line up
    assert lines[-1].startswith("▓")          # torn hem is the bottom edge
    assert all(len(line) <= 22 for line in lines)


def test_banner_prints_the_art_and_title(monkeypatch):
    buffer = io.StringIO()
    monkeypatch.setattr(output, "console", Console(file=buffer, width=100))

    output.banner()
    text = buffer.getvalue()

    assert "█" in text
    assert "▓" in text
    assert "G H O S T T R A C K" in text
    assert "v3.0.0" in text
    assert "precision over features" in text


def test_art_keeps_every_line_the_same_width_after_centring():
    rendered = output._art_text().plain.splitlines()
    widths = {len(line) for line in rendered}
    assert len(widths) == 1, widths


def test_results_are_printed_after_the_animation_stops(monkeypatch):
    """Regression: emitting inside the spinner block let the repaint erase the
    table, which is what scrambled the menu output."""
    from types import SimpleNamespace

    from ghosttrack import cli
    from ghosttrack.models import Report

    events = []

    class FakeLoading:
        def __enter__(self):
            events.append("start")
            return self

        def __exit__(self, *exc):
            events.append("stop")

        def tick(self, n=1):
            pass

        def set_total(self, n):
            pass

    monkeypatch.setattr(cli, "_loading", lambda *a, **k: FakeLoading())
    monkeypatch.setattr(cli, "emit", lambda report, fmt, out=None: events.append("emit"))
    monkeypatch.setattr(cli.username_mod, "track",
                        lambda *a, **k: Report(query="x", module="username"))

    args = SimpleNamespace(format="table", output=None)
    cli._dispatch("user", "x", None, args)

    assert events == ["start", "stop", "emit"]


def test_reports_missing_everything(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "KEYS_FILE", tmp_path / "none.yaml")
    monkeypatch.setattr(config, "_keys_cache", None)
    monkeypatch.setattr(config, "GOOGLE_KEY", None)

    client = HttpClient()
    line = _ready_line(client).plain
    client.close()

    assert "cookies: none" in line
    assert "google key: missing" in line
    assert "bssid key: missing" in line


def test_reports_ready_state(tmp_path, monkeypatch, tmpdir):
    keys = tmp_path / "keys.yaml"
    keys.write_text(
        'google:\n'
        '  photos:\n    key: "k1"\n    origin: "https://photos.google.com"\n'
        '  geolocation:\n    key: "k2"\n',
        encoding="utf-8")
    monkeypatch.setattr(config, "KEYS_FILE", keys)
    monkeypatch.setattr(config, "_keys_cache", None)

    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text(
        "# Netscape HTTP Cookie File\n"
        ".google.com\tTRUE\t/\tTRUE\t0\tSAPISID\tabc\n",
        encoding="utf-8")

    client = HttpClient(cookies_path=str(cookie_file))
    line = _ready_line(client).plain
    client.close()

    assert "cookies: 1 domain(s)" in line
    assert "google key: set" in line
    assert "bssid key: set" in line
