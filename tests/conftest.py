import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep every test away from the real ~/.ghosttrack."""
    monkeypatch.setenv("GHOSTTRACK_HOME", str(tmp_path / "gt"))
