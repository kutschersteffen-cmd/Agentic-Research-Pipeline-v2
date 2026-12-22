"""Voting dashboards, slice B (spec voting-dashboards): funds and legal entities in `vote_*`. Fixture G is fixture F of
`one-voting-store` plus `funds.json`: meeting 1 is held by funds 1 and 2, meetings 2 and 3 by fund 1."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from arp.db.postgres_models import VoteFundModel, VoteMeetingFundModel
from arp.db.session import transaction
from arp.domains.stewardiq.vds_load import load_vds
from tests.test_vds_load_pg import _fixture

BASE = "/api/stewardship/voting/votes"
FUNDS = {"data": [
    {"fundID": 1, "fundName": "Alpha Growth", "FundFamilyID": 454, "FundFamilyName": "Alpha Asset Management"},
    {"fundID": 2, "fundName": "Beta Index 600", "FundFamilyID": 456, "FundFamilyName": "Beta Funds S.A."},
]}  # fmt: skip


@pytest.fixture
def client(pg, monkeypatch):
    from arp.api.main import app
    from arp.config import get_settings
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_SKIP_CUTOVER_CHECK", "1")
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def _load(pg, directory):
    with transaction(pg) as s:
        return load_vds(s, directory, years=[2024, 2025], customer_id=1)


@pytest.fixture
def g(pg, tmp_path):
    _fixture(tmp_path)
    (tmp_path / "funds.json").write_text(json.dumps(FUNDS), encoding="utf-8")
    return tmp_path


@pytest.fixture
def loaded(pg, g):
    _load(pg, g)


def _stats(client, **params):
    res = client.get(f"{BASE}/stats", params={"source": "vds", **params})
    assert res.status_code == 200, res.text
    return res.json()


def test_load_creates_funds_and_links_and_is_idempotent(pg, g):  # AC-10, AC-11
    first = _load(pg, g)
    assert first["funds"] == {"created": 2, "updated": 0, "unchanged": 0}
    assert first["meeting_funds"] == {"created": 4, "updated": 0, "unchanged": 0}
    assert first["meetings"]["created"] == 3
    second = _load(pg, g)
    assert second["funds"] == {"created": 0, "updated": 0, "unchanged": 2}
    assert second["meeting_funds"] == {"created": 0, "updated": 0, "unchanged": 4}
    with transaction(pg) as s:
        assert s.scalar(select(func.count()).select_from(VoteFundModel)) == 2
        assert s.scalar(select(func.count()).select_from(VoteMeetingFundModel)) == 4


def test_funds_are_added_to_a_store_loaded_without_them(pg, g):  # AC-12
    _load(pg, g)
    with transaction(pg) as s:  # the state slice 1 left: meetings, items and decisions, no fund rows
        s.execute(delete(VoteMeetingFundModel))
        s.execute(delete(VoteFundModel))
        assert s.scalar(select(func.count()).select_from(VoteFundModel)) == 0
    again = _load(pg, g)
    assert again["meetings"] == {"created": 0, "updated": 0, "unchanged": 3}
    assert again["items"]["created"] == 0 and again["decisions"]["created"] == 0
    assert again["funds"] == {"created": 2, "updated": 0, "unchanged": 0}
    assert again["meeting_funds"] == {"created": 4, "updated": 0, "unchanged": 0}


def test_a_fund_without_funds_json_is_named_by_its_id(client, pg, g):  # AC-13
    (g / "funds.json").unlink()
    _load(pg, g)
    rows = {f["fund_id"]: f for f in client.get(f"{BASE}/funds").json()}
    assert rows["1:1"]["name"] == "Fund 1" and rows["1:1"]["legal_entity"] is None


def test_a_later_load_without_funds_json_keeps_the_names(pg, g):
    _load(pg, g)
    (g / "funds.json").unlink()
    again = _load(pg, g)
    assert again["funds"] == {"created": 0, "updated": 0, "unchanged": 2}
    with transaction(pg) as s:
        assert s.get(VoteFundModel, "1:1").name == "Alpha Growth"


def test_legal_entity_filter(client, loaded):  # AC-14
    body = _stats(client, group_by="year", legal_entity="Beta Funds S.A.")
    assert body["totals"]["meetings"] == 1 and body["totals"]["items"] == 3


def test_fund_filter_counts_an_item_once(client, loaded):  # AC-15
    res = client.get(BASE, params={"source": "vds", "fund": ["1:1", "1:2"]})
    assert res.status_code == 200 and res.json()["total"] == 6
    assert client.get(BASE, params={"source": "vds", "fund": "1:2"}).json()["total"] == 3


def test_fund_and_legal_entity_together_are_either(client, loaded):
    body = _stats(client, group_by="year", fund="1:2", legal_entity="Alpha Asset Management")
    assert body["totals"]["items"] == 6


def test_fund_list(client, loaded):  # AC-16
    assert client.get(f"{BASE}/funds").json() == [
        {"fund_id": "1:1", "name": "Alpha Growth", "legal_entity": "Alpha Asset Management", "meetings": 3},
        {"fund_id": "1:2", "name": "Beta Index 600", "legal_entity": "Beta Funds S.A.", "meetings": 1},
    ]


def test_unknown_fund_is_refused(client, loaded):  # AC-17
    assert client.get(BASE, params={"fund": "9:9"}).status_code == 422
    assert client.get(f"{BASE}/stats", params={"group_by": "year", "fund": "9:9"}).status_code == 422


def test_fund_groups_are_saved_and_read_back(client, loaded):  # AC-18
    assert client.get(f"{BASE}/fund-groups").json() == []
    group = [{"name": "Beta only", "fund_ids": ["1:2"]}]
    assert client.put(f"{BASE}/fund-groups", json=group).json() == group
    assert client.get(f"{BASE}/fund-groups").json() == group


@pytest.mark.parametrize(
    "groups",
    [
        [{"name": "A", "fund_ids": ["1:1"]}, {"name": "A", "fund_ids": ["1:2"]}],
        [{"name": " ", "fund_ids": ["1:1"]}],
        [{"name": "A", "fund_ids": ["9:9"]}],
    ],
)
def test_bad_fund_groups_are_refused(client, loaded, groups):
    assert client.put(f"{BASE}/fund-groups", json=groups).status_code == 422
    assert client.get(f"{BASE}/fund-groups").json() == []
