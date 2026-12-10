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
