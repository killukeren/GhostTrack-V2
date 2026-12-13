"""Cookie file inspection tests.

The point of the module is to tell a user whether their export is usable
without ever printing the secret values.
"""

from ghosttrack.cookies import inspect
from ghosttrack.models import Status

GOOD = (
    "# Netscape HTTP Cookie File\n"
    ".google.com\tTRUE\t/\tTRUE\t0\tSAPISID\tSECRETVALUE\n"
    ".google.com\tTRUE\t/\tTRUE\t0\tSID\tOTHERSECRET\n"
    ".youtube.com\tTRUE\t/\tFALSE\t0\tPREF\tsomepref\n"
)

NO_SAPISID = (
    "# Netscape HTTP Cookie File\n"
    ".google.com\tTRUE\t/\tTRUE\t0\tSID\tOTHERSECRET\n"
)


def _write(tmp_path, content: str):
    path = tmp_path / "cookies.txt"
    path.write_text(content, encoding="utf-8")
    return path


def value(report, field):
    return next(f for f in report.findings if f.source == field).data["value"]


def test_good_file_reports_sapisid(tmp_path):
    report = inspect(str(_write(tmp_path, GOOD)))
    assert not report.errors
    assert value(report, "SAPISID") == "present"
    assert value(report, "cookies") == 3


def test_domains_are_listed(tmp_path):
    report = inspect(str(_write(tmp_path, GOOD)))
    domains = value(report, "domains")
    assert "google.com" in domains and "youtube.com" in domains


def test_missing_sapisid_is_called_out(tmp_path):
    report = inspect(str(_write(tmp_path, NO_SAPISID)))
    assert value(report, "SAPISID") == "absent"
    notes = [f for f in report.findings if f.source == "note"]
    assert any("without SAPISID" in n.data["value"] for n in notes)


def test_values_are_never_printed(tmp_path):
    report = inspect(str(_write(tmp_path, GOOD)))
    blob = str(report.to_dict())
    assert "SECRETVALUE" not in blob
    assert "OTHERSECRET" not in blob


def test_missing_file_is_an_error(tmp_path):
    report = inspect(str(tmp_path / "absent.txt"))
    assert report.errors
    assert "not found" in report.errors[0].note


def test_wrong_format_is_an_error(tmp_path):
    path = tmp_path / "bogus.txt"
    path.write_text("this is not a cookie file\n", encoding="utf-8")
    report = inspect(str(path))
    assert report.errors
    assert "Netscape" in report.errors[0].note


def test_disclaimer_warns_about_the_secret(tmp_path):
    report = inspect(str(_write(tmp_path, GOOD)))
    assert "password" in report.meta["disclaimer"]
