"""Report / Finding model: the data contract every renderer relies on."""

import csv
import io
import json

from ghosttrack.models import Confidence, Finding, Report, Status
from ghosttrack.output import render_csv, render_json, render_jsonl


def _report():
    r = Report(query="target", module="username")
    r.add(Finding(kind="username", key="target", source="GitHub",
                  status=Status.FOUND, url="https://github.com/target",
                  confidence=Confidence.FIRM, note="HTTP 200"))
    r.add(Finding(kind="username", key="target", source="Quora",
                  status=Status.SKIPPED, note="butuh login"))
    r.add(Finding(kind="username", key="target", source="Reddit",
                  status=Status.NOT_FOUND, note="HTTP 404"))
    return r


def test_counts_group_by_status():
    counts = _report().counts()
    assert counts["found"] == 1
    assert counts["skipped"] == 1
    assert counts["not_found"] == 1


def test_found_property_excludes_errors_and_skips():
    report = _report()
    assert len(report.found) == 1
    assert report.found[0].source == "GitHub"


def test_json_roundtrip():
    payload = json.loads(render_json(_report()))
    assert payload["module"] == "username"
    assert len(payload["findings"]) == 3
    assert payload["generated_at"].endswith("Z")


def test_jsonl_has_one_line_per_finding():
    lines = [line for line in render_jsonl(_report()).splitlines() if line]
    assert len(lines) == 3
    for line in lines:
        obj = json.loads(line)
        assert obj["query"] == "target"
        assert obj["module"] == "username"


def test_csv_has_header_and_rows():
    rows = list(csv.reader(io.StringIO(render_csv(_report()))))
    assert rows[0][0] == "module"
    assert len(rows) == 4


def test_finding_defaults_are_utc():
    f = Finding(kind="ip", key="1.1.1.1", source="x")
    assert f.ts.endswith("Z")
    assert f.status == Status.UNKNOWN
