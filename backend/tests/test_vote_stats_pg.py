"""One voting store, slice 2 (spec one-voting-store): the figures, the vote lines and the download over `vote_*`.
Fixture F is loaded with the slice 1 loader (`source = vds`), so other votes in the database do not count."""

from __future__ import annotations

import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from arp.api.routers import stewardship_voting_stats
from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_stats
from arp.domains.stewardiq.vds_load import load_vds
from tests.test_vds_load_pg import _fixture

BASE = "/api/stewardship/voting/votes"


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


@pytest.fixture
def loaded(pg, tmp_path):
    _fixture(tmp_path)
    with transaction(pg) as s:
        load_vds(s, tmp_path, years=[2024, 2025], customer_id=1)


def _stats(client, **params):
    res = client.get(f"{BASE}/stats", params={"source": "vds", **params})
    assert res.status_code == 200, res.text
    return res.json()


def _rows(body):
    return {r["key"]: r for r in body["rows"]}


def test_stats_by_year(client, loaded):  # AC-11
    body = _stats(client, group_by="year")
    assert body["totals"] == {"meetings": 3, "items": 6, "voted": 6, "against_management": 3, "against_pct": 50.0}
    assert [(r["key"], r["items"], r["against_management"], r["against_pct"]) for r in body["rows"]] == [("2024", 1, 1, 100.0), ("2025", 5, 2, 40.0)]


def test_stats_by_category(client, loaded):  # AC-12
    rows = _rows(_stats(client, group_by="category"))
    assert {k: (r["items"], r["against_management"]) for k, r in rows.items()} == {
        "DIRECTOR ELECTIONS": (2, 1), "SECTION 14A SAY-ON-PAY VOTES": (1, 1), "ENVIRONMENT OR CLIMATE": (1, 1),
        "AUDIT-RELATED": (1, 0), "CORPORATE GOVERNANCE": (1, 0),
    }  # fmt: skip


def test_stats_by_region_country_sector(client, loaded):  # AC-13, AC-14
    regions = _rows(_stats(client, group_by="region"))
    assert (regions["Europe (ex-UK)"]["items"], regions["Europe (ex-UK)"]["against_management"]) == (4, 3)
    assert (regions["North America"]["items"], regions["North America"]["against_management"]) == (2, 0)
    assert {k: r["items"] for k, r in _rows(_stats(client, group_by="country")).items()} == {"DE": 4, "US": 2}
    assert {k: r["items"] for k, r in _rows(_stats(client, group_by="sector")).items()} == {"Unknown": 6}


def test_ranking_needs_five_voted_items(client, loaded):  # AC-15
    body = _stats(client, group_by="company", sort="against_pct")
    assert body["rows"] == [] and body["totals"]["items"] == 6
    assert list(_rows(_stats(client, group_by="company"))) == ["Alpha AG", "Beta Inc"]


def test_company_filter_and_search(client, loaded):  # AC-16, AC-17
    assert _stats(client, group_by="year", company="Alpha AG")["totals"] == {"meetings": 2, "items": 4, "voted": 4, "against_management": 3, "against_pct": 75.0}
    body = _stats(client, group_by="year", q="clawback")
    assert (body["totals"]["meetings"], body["totals"]["items"]) == (1, 1)
    votes = client.get(BASE, params={"source": "vds", "q": "clawback"}).json()
    assert votes["total"] == 1 and votes["items"][0]["company"] == "Alpha AG"


def test_name_picks_companies_and_only_with_company(client, loaded):
    assert list(_rows(_stats(client, group_by="company", name="alp"))) == ["Alpha AG"]
    assert client.get(f"{BASE}/stats", params={"group_by": "year", "name": "alp"}).status_code == 422


def test_vote_lines_are_ordered_and_paged(client, loaded):  # AC-18
    body = client.get(BASE, params={"source": "vds", "against_only": "true", "limit": 2}).json()
    assert body["total"] == 3 and len(body["items"]) == 2
    assert {(i["meeting_date"], i["company"]) for i in body["items"]} == {("2025-05-01", "Alpha AG")}
    line = client.get(BASE, params={"source": "vds", "q": "clawback"}).json()["items"][0]
    assert (line["vote"], line["against_management"], line["rationale"], line["country"], line["source"]) == ("against", True, "3.2.8 clawback missing", "DE", "vds")
    assert line["categories"] == ["SECTION 14A SAY-ON-PAY VOTES"] and line["proponent"] == "issuer"


def test_export_csv_and_xlsx_keep_formulas_as_text(client, loaded):  # AC-19, AC-20
    res = client.get(f"{BASE}/export", params={"format": "csv", "source": "vds"})
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    lines = res.text.splitlines()
    assert len(lines) == 7 and lines[0].startswith("\ufeffMeeting date,Company,ISIN") and "'=HYPERLINK(1)" in res.text
    res = client.get(f"{BASE}/export", params={"format": "xlsx", "source": "vds"})
    book = load_workbook(io.BytesIO(res.content))
    assert book.sheetnames == ["Votes"]
    cells = [c for row in book["Votes"].iter_rows() for c in row if c.value == "'=HYPERLINK(1)"]
    assert len(list(book["Votes"].iter_rows())) == 7 and len(cells) == 1 and cells[0].data_type == "s"
    assert client.get(f"{BASE}/export", params={"format": "pptx"}).status_code == 422  # AC-21


def test_export_refuses_too_many_rows(client, loaded, monkeypatch):  # AC-23
    monkeypatch.setattr(vote_stats, "EXPORT_LIMIT", 5)
    res = client.get(f"{BASE}/export", params={"format": "csv", "source": "vds"})
    assert res.status_code == 422 and res.json()["detail"] == "Too many rows to export; narrow the filters."


def test_routes_need_a_signed_in_user(pg):  # AC-22
    app = FastAPI()
    app.include_router(stewardship_voting_stats.router)
    anonymous = TestClient(app, client=("203.0.113.5", 5000))
    assert anonymous.get(f"{BASE}/stats", params={"group_by": "year"}).status_code == 401
    assert anonymous.get(BASE).status_code == 401
    assert anonymous.get(f"{BASE}/export", params={"format": "csv"}).status_code == 401


def test_item_with_two_decisions_counts_once(client, pg):  # AC-24
    with transaction(pg) as s:
        s.add(VoteMeetingModel(meeting_id="m", source="t", external_id="m", issuer_name="Co"))
        s.flush()
        s.add(VoteItemModel(item_id="i", source="t", external_id="i", meeting_id="m", categories=["X"]))
        s.flush()
        s.add_all([VoteDecisionModel(decision_id="a", source="t", external_id="a", item_id="i", vote="for", against_management=False),
                   VoteDecisionModel(decision_id="b", source="t", external_id="b", item_id="i", vote="against", against_management=True)])  # fmt: skip
    body = client.get(f"{BASE}/stats", params={"group_by": "company", "source": "t"}).json()
    assert body["totals"] == {"meetings": 1, "items": 1, "voted": 1, "against_management": 1, "against_pct": 100.0}
    assert client.get(BASE, params={"source": "t"}).json()["items"][0]["vote"] == "against"
    assert [client.get(BASE, params={"source": "t", "vote": v}).json()["total"] for v in ("against", "for")] == [1, 0]


def test_totals_match_the_ask_summary(client, loaded):  # AC-25
    totals = client.get(f"{BASE}/stats", params={"group_by": "year"}).json()["totals"]
    summary = client.post("/api/semantic/query/votes", json={"summary_only": True}).json()["summary"]
    assert totals["items"] == summary["total_items"] and totals["against_management"] == summary["against_management_count"]


def test_filters_combine_with_or_inside_and_between(client, loaded):  # AC-41
    body = _stats(client, group_by="year", year=2025, country=["DE", "US"], proponent="issuer")
    assert body["totals"] == {"meetings": 2, "items": 4, "voted": 4, "against_management": 1, "against_pct": 25.0}


def test_category_filter_works_on_all_three_routes(client, loaded):
    body = _stats(client, group_by="year", category=["DIRECTOR ELECTIONS", "AUDIT-RELATED"])
    assert body["totals"]["items"] == 3
    lines = client.get(BASE, params={"source": "vds", "category": ["DIRECTOR ELECTIONS", "AUDIT-RELATED"]})
    assert lines.status_code == 200, lines.text
    assert lines.json()["total"] == 3
    export = client.get(f"{BASE}/export", params={"source": "vds", "category": "AUDIT-RELATED", "format": "csv"})
    assert export.status_code == 200, export.text
    assert len(export.text.strip().splitlines()) == 2  # header and the one audit-related item


def test_then_by_crosses_two_groups(client, loaded):  # the charts: heat map, one line per group, small multiples
    one = _rows(_stats(client, group_by="year"))
    two = _stats(client, group_by="year", then_by="region")
    assert all(r["key2"] for r in two["rows"])
    assert {r["key"] for r in two["rows"]} == set(one)
    for year, row in one.items():  # the cells of a year add up to the year (an item has one region)
        cells = [r for r in two["rows"] if r["key"] == year]
        assert sum(c["items"] for c in cells) == row["items"]
        assert sum(c["against_management"] for c in cells) == row["against_management"]
    assert two["totals"] == _stats(client, group_by="year")["totals"]
    assert all(r["key2"] is None for r in _stats(client, group_by="year")["rows"])


def test_then_by_keeps_the_order_of_the_first_groups(client, loaded):  # largest first stays largest first under a split
    ranked = [r["key"] for r in _stats(client, group_by="category")["rows"]]
    assert ranked != sorted(ranked)
    crossed = [r["key"] for r in _stats(client, group_by="category", then_by="year")["rows"]]
    assert list(dict.fromkeys(crossed)) == ranked


def test_a_split_leaves_nothing_out_the_left_out_groups_are_other(client, loaded):  # review of PR 858
    one = _rows(_stats(client, group_by="year"))
    two = _stats(client, group_by="year", then_by="company", then_limit=1)
    assert {r["key"] for r in two["rows"]} == set(one)  # no year disappears
    for year, row in one.items():
        cells = [r for r in two["rows"] if r["key"] == year]
        assert sum(c["items"] for c in cells) == row["items"]
        assert sum(c["voted"] for c in cells) == row["voted"]
        assert sum(c["against_management"] for c in cells) == row["against_management"]
    assert {r["key2"] for r in two["rows"]} == {"Alpha AG", "Other"}
    assert [r["key2"] for r in two["rows"] if r["key"] == "2025"] == ["Alpha AG", "Other"]  # Other comes last


def test_then_by_keeps_the_top_second_groups(client, loaded):
    body = _stats(client, group_by="year", then_by="category", then_limit=2)
    assert len({r["key2"] for r in body["rows"]} - {"Other"}) == 2  # the other categories are one `Other` part
    assert client.get(f"{BASE}/stats", params={"group_by": "year", "then_by": "year"}).status_code == 422
