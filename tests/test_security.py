import argparse
import os
import stat

import pytest
from PIL import Image

from ghosttrack.core import config, ui
from ghosttrack.modules import exif_gps, history
from ghosttrack.services import export, mapgen

ESC = "\x1b"


def test_sanitize_strips_terminal_escapes():
    dirty = f"Canon{ESC}[2J{ESC}]0;PWNED\x07\x9b31m"
    clean = ui.sanitize(dirty)
    assert ESC not in clean and "\x07" not in clean and "\x9b" not in clean
    assert clean.startswith("Canon")


def test_kv_and_messages_sanitize(capsys):
    ui.kv("a", f"x{ESC}[2Jy")
    ui.error(f"bad{ESC}[H")
    out = capsys.readouterr().out
    assert "[2J" in out and ESC not in out.replace(ui.Wh, "").replace(ui.Gr, "").replace(ui.Re, "").replace(ui.Rs, "")


def test_malicious_exif_does_not_reach_terminal(tmp_path, capsys):
    p = tmp_path / "evil.jpg"
    exif = Image.Exif()
    exif[271] = f"Canon{ESC}[2J{ESC}]0;PWNED\x07"
    exif[0x8825] = {1: "N", 2: (1.0, 2.0, 3.0), 3: "E", 4: (4.0, 5.0, 6.0)}
    Image.new("RGB", (4, 4)).save(p, exif=exif)
    exif_gps.run(argparse.Namespace(image=str(p), map=False, open=False))
    out = capsys.readouterr().out
    assert "Canon" in out and ESC not in out and "\x07" not in out


def test_history_output_is_sanitized(capsys):
    export.log_history("ip", f"1.1.1.1{ESC}[2J", "ok")
    history.run(argparse.Namespace(n=5))
    assert ESC not in capsys.readouterr().out


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_files_and_dirs_are_private(tmp_path):
    export.log_history("ip", "1.1.1.1", "x")
    mode = lambda p: stat.S_IMODE(p.stat().st_mode)
    assert mode(config.history_file()) == 0o600
    assert mode(config.home_dir()) == 0o700
    page = mapgen.write_map([{"label": "a", "lat": 1.0, "lon": 2.0}], "T", "x")
    assert mode(page) == 0o600 and mode(page.parent) == 0o700


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_existing_loose_permissions_are_tightened():
    home = config.home_dir()
    home.mkdir(parents=True)
    home.chmod(0o755)
    (home / "history.jsonl").write_text("")
    (home / "history.jsonl").chmod(0o644)
    export.log_history("ip", "1.1.1.1", "x")
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    assert stat.S_IMODE((home / "history.jsonl").stat().st_mode) == 0o600


def test_history_can_be_disabled_and_cleared(monkeypatch):
    monkeypatch.setattr(config, "HISTORY_ENABLED", False)
    export.log_history("ip", "a", "b")
    assert export.read_history() == []
    monkeypatch.setattr(config, "HISTORY_ENABLED", True)
    export.log_history("ip", "a", "b")
    export.log_history("ip", "c", "d")
    assert export.clear_history() == 2
    assert export.read_history() == []
    assert export.clear_history() == 0
