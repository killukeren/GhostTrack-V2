"""Dependency check: the message must be clear, never a raw traceback."""

import sys

from ghosttrack import _deps


def test_missing_finds_nothing_when_deps_installed():
    assert _deps.missing() == []


def test_explain_mentions_interpreter_and_command():
    text = _deps.explain([("phonenumbers", "phonenumbers")])
    assert sys.executable in text
    assert "pip install" in text
    assert "phonenumbers" in text
    assert "python3" in text  # peringatan beda interpreter Windows


def test_required_list_has_core_packages():
    names = {pip for _, pip, required in _deps.REQUIRED if required}
    assert {"requests", "rich", "PyYAML", "phonenumbers"} <= names


def test_optional_dep_not_enforced():
    required = {pip for _, pip, required in _deps.REQUIRED if required}
    assert "dnspython" not in required
