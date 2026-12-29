"""Spec stewardship-speed, slice 2 (AC-10 to AC-13): the house build's version check reads row `xmin`, and the kept
build is handed out as a shallow copy. Store S is the one of `test_house_universe_cache.py`."""

from __future__ import annotations

import pytest

from arp.config import get_settings
from arp.stewardship import alerts_feed, house, universe
from arp.stewardship.sample import load_sample
from tests.test_house_universe_cache import _sql, store_s  # noqa: F401 -- store_s is a fixture, used by name below

pytestmark = pytest.mark.usefixtures("store_s")


@pytest.fixture(autouse=True)
def _no_kept_build():
    universe.clear_kept_build()
    yield
    universe.clear_kept_build()


WRITES = {
    "holdings update": "UPDATE holdings SET market_value_eur = market_value_eur + 1 WHERE security_id = 'C1-EQ' AND as_of_date = '2026-10-31'",
    "securities update": "UPDATE securities SET name = name || 'x' WHERE security_id = 'C1-EQ'",
    "portfolios update": "UPDATE portfolios SET name = name || 'x' WHERE portfolio_id = 'P1'",
    "security_resolutions insert": "INSERT INTO security_resolutions (security_id, company_id, confidence, method, needs_review, resolved_at) VALUES ('fresh-sec', 'C1', 1.0, 'manual', false, '2026-10-31')",
    "holdings delete": "DELETE FROM holdings WHERE security_id = 'C1-EQ' AND as_of_date = '2026-10-31'",
}


def test_an_unchanged_input_has_the_same_version():
    # AC-11
    settings = get_settings()
    assert universe.input_version(settings) == universe.input_version(settings)


@pytest.mark.parametrize("statement", WRITES.values(), ids=WRITES.keys())
def test_every_write_changes_the_version(statement):
    # AC-10
    settings = get_settings()
    before = universe.input_version(settings)
    _sql(statement)
    assert universe.input_version(settings) != before


def test_a_company_update_changes_the_version():
    # AC-10: companies
    settings = get_settings()
    before = universe.input_version(settings)
    _sql("UPDATE companies SET name = name || 'x' WHERE id = (SELECT company_id FROM company_identifiers WHERE value = 'C1')")
    assert universe.input_version(settings) != before


def test_a_caller_may_edit_the_universe_it_gets():
    # AC-12
    first = house.house_universe()
    issuers, note = len(first["issuers"]), first.get("note")
    first["issuers"][0]["fields"]["probe"] = 1
    first["issuers"].append({})
    first["note"] = "x"
    second = house.house_universe()
    assert "probe" not in second["issuers"][0]["fields"]
    assert len(second["issuers"]) == issuers and second.get("note") == note


def test_the_alert_fields_of_one_load_do_not_reach_the_next(monkeypatch):
    # AC-13
    def issuer(sample: dict) -> dict:
        return sample["issuers"][0]

    x = issuer(house.house_universe())["issuer_id"]
    plain = issuer(load_sample(votes=[], alerts=[]))["fields"]
    with monkeypatch.context() as m:
        m.setattr(alerts_feed, "issuer_fields", lambda _alerts: {x: {"alert.probe": 1}})
        assert issuer(load_sample(votes=[], alerts=[]))["fields"]["alert.probe"] == 1
    after = issuer(load_sample(votes=[], alerts=[]))["fields"]
    assert "alert.probe" not in after and after == plain
