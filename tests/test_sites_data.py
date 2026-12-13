"""Integrity checks for data/sites.yaml.

An incomplete rule is more dangerous than no rule: it still produces output,
just the wrong one. These tests refuse half-finished rules.
"""

from pathlib import Path

import pytest
import yaml

SITES_FILE = Path(__file__).resolve().parents[1] / "data" / "sites.yaml"
VALID_TYPES = {"status_code", "message", "response_url", "api", "title",
               "combine"}


@pytest.fixture(scope="module")
def sites():
    with open(SITES_FILE, encoding="utf-8") as fh:
        return yaml.safe_load(fh)["sites"]


def test_file_has_sites(sites):
    assert len(sites) >= 30


def test_every_site_has_required_fields(sites):
    for site in sites:
        assert site.get("name"), f"entri tanpa name: {site}"
        assert site.get("url"), f"{site['name']}: url kosong"


def test_url_has_username_placeholder(sites):
    for site in sites:
        if site.get("disabled"):
            continue
        url = site["url"]
        assert "{}" in url or "{u}" in url, (
            f"{site['name']}: url has no {{}} or {{u}} placeholder")


def test_enabled_sites_have_valid_check_type(sites):
    for site in sites:
        if site.get("disabled"):
            continue
        check = site.get("check")
        assert check, f"{site['name']}: enabled site without a check"
        assert check.get("type") in VALID_TYPES, (
            f"{site['name']}: invalid rule type {check.get('type')}")


def test_message_rules_declare_a_signal(sites):
    """A `message` rule needs a negative OR a positive marker.
    Without either, every page is reported as found."""
    for site in sites:
        if site.get("disabled"):
            continue
        check = site.get("check") or {}
        if check.get("type") == "message":
            assert check.get("not_found_msgs") or check.get("found_msgs"), (
                f"{site['name']}: message rule without any marker")


def test_status_code_rules_declare_codes(sites):
    for site in sites:
        if site.get("disabled"):
            continue
        check = site.get("check") or {}
        if check.get("type") == "status_code":
            assert check.get("found_codes"), (
                f"{site['name']}: status_code without found_codes")


def test_disabled_sites_explain_why(sites):
    for site in sites:
        if site.get("disabled"):
            assert site.get("disabled_reason"), (
                f"{site['name']}: disabled without a reason")


def test_selftest_fixtures_present_on_testable_sites(sites):
    """Sites testable without a session must have fixtures.
    `requires_auth` sites are only tested when the user supplies cookies."""
    missing = [
        s["name"] for s in sites
        if not s.get("disabled")
        and not s.get("requires_auth")
        and (not s.get("username_claimed") or not s.get("username_unclaimed"))
    ]
    assert not missing, f"sites without selftest fixtures: {missing}"


def test_no_false_positive_generic_200_rule(sites):
    """No enabled site may claim "HTTP 200 means exists" while answering 200
    for every user."""
    known_flaky = {"quora", "x / twitter", "linkedin", "threads",
                   "snapchat", "shopee", "medium"}
    for site in sites:
        if site["name"].lower() in known_flaky:
            check = site.get("check") or {}
            if not site.get("disabled"):
                assert check.get("type") != "status_code", (
                    f"{site['name']}: this site answers 200 for every user, "
                    "a status_code rule is a guaranteed false positive")
