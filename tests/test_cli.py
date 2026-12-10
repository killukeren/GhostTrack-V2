import pytest

from ghosttrack import cli


def test_parser_has_all_commands():
    parser = cli.build_parser()
    for cmd in ("ip", "myip", "phone", "username", "exif", "history"):
        assert parser.parse_args([cmd] + (["x"] if cmd in ("phone", "username", "exif") else [])).command == cmd


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0 and "GhostTrack" in capsys.readouterr().out


def test_phone_command_bad_input_returns_1():
    assert cli.main(["phone", "abc"]) == 1


def test_menu_exit(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "0")
    assert cli.main([]) == 0


def test_menu_invalid_then_exit(monkeypatch):
    answers = iter(["abc", "", "0"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert cli.main([]) == 0


def test_json_error_goes_to_stderr(capsys):
    assert cli.main(["ip", "10.0.0.1", "--json"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "private" in captured.err


def test_exif_menu_checks_file_before_asking(monkeypatch, capsys):
    from ghosttrack.modules import exif_gps
    answers = iter(["/no/such/file.jpg"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    exif_gps.interactive()
    assert "not a file" in capsys.readouterr().out
