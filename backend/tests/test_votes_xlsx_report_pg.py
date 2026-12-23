"""Voting dashboards, slice C (spec voting-dashboards): `GET /votes/report`, the Excel votes report on fixture G."""

# ruff: noqa: F811  (the fixtures of test_vote_funds_pg are imported, then used by name)
from __future__ import annotations

import io

from openpyxl import load_workbook
from sqlalchemy import func, select

from arp.db.postgres_models import VoteItemModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_stats
from tests.test_vote_funds_pg import BASE, client, g, loaded  # noqa: F401

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _report(client, **params):
    res = client.get(f"{BASE}/report", params={"format": "xlsx", "source": "vds", **params})
    assert res.status_code == 200, res.text
    return res, load_workbook(io.BytesIO(res.content))


def _rows(sheet):
    return [[c.value for c in row] for row in sheet.iter_rows()]


def test_all_funds_report_has_summary_and_votes(client, loaded):  # AC-20, AC-21
    res, book = _report(client)
    assert res.headers["content-type"].startswith(XLSX)
    assert 'filename="votes-report-all.xlsx"' in res.headers["content-disposition"]
    assert book.sheetnames == ["Summary", "Votes"]
    rows = _rows(book["Summary"])
    assert rows[0][:2] == ["Scope", "All funds"] and rows[1][:2] == ["Years", "2024-2025"] and rows[2][:2] == ["Source", "vds"]
    assert rows[3][0] == "Created"
    assert rows[5][:9] == ["Category", "Items", "For", "Against", "Abstain", "Withhold or other", "No vote", "Against management", "Against %"]


def test_summary_rows_per_category_and_total(client, loaded):  # AC-22, AC-23
    _, book = _report(client)
    by_name = {r[0]: r for r in _rows(book["Summary"])[6:]}
    assert by_name["DIRECTOR ELECTIONS"][1:] == [2, 1, 1, 0, 0, 0, 1, 50]
    assert by_name["SECTION 14A SAY-ON-PAY VOTES"][1:] == [1, 0, 1, 0, 0, 0, 1, 100]
    assert by_name["Total"][1] == 6 and list(by_name)[-1] == "Total"
    for row in by_name.values():
        assert sum(row[2:7]) == row[1]


def test_votes_sheet_is_sorted_and_text_is_safe(client, loaded):  # AC-24
    _, book = _report(client)
    rows = _rows(book["Votes"])
    assert rows[0][:2] == ["Company", "Country"] and len(rows) == 7
    keys = [(r[0], r[2]) for r in rows[1:]]
    assert keys == sorted(keys)
    assert "'=HYPERLINK(1)" in [r[4] for r in rows[1:]]


def test_funds_column_lists_every_fund_of_the_meeting(client, loaded):  # AC-25
    _, book = _report(client)
    funds = {r[0]: r[10] for r in _rows(book["Votes"])[1:] if r[2] and r[2].year == 2025}
    assert funds["Alpha AG"] == "Alpha Growth;Beta Index 600"


def test_legal_entity_report(client, loaded):  # AC-26
    res, book = _report(client, legal_entity="Beta Funds S.A.")
    assert 'filename="votes-report-legal-entity-beta-funds-s-a.xlsx"' in res.headers["content-disposition"]
    assert _rows(book["Summary"])[0][:2] == ["Scope", "Legal entity: Beta Funds S.A."]
    votes = _rows(book["Votes"])
    assert len(votes) == 4 and {r[10] for r in votes[1:]} == {"Beta Index 600"}
    assert {r[0]: r for r in _rows(book["Summary"])[6:]}["Total"][1] == 3


def test_fund_and_group_report(client, loaded):  # AC-27
    assert client.put(f"{BASE}/fund-groups", json=[{"name": "Beta only", "fund_ids": ["1:2"]}]).status_code == 200
    res, book = _report(client, fund="1:2")
    assert _rows(book["Summary"])[0][:2] == ["Scope", "Fund: Beta Index 600"]
    assert 'filename="votes-report-fund-beta-index-600.xlsx"' in res.headers["content-disposition"]
    assert len(_rows(book["Votes"])) == 4
    res, book = _report(client, group="Beta only")
    assert _rows(book["Summary"])[0][:2] == ["Scope", "Fund group: Beta only"]
    assert 'filename="votes-report-group-beta-only.xlsx"' in res.headers["content-disposition"]
    assert len(_rows(book["Votes"])) == 4
    assert client.get(f"{BASE}/report", params={"format": "xlsx", "group": "Nope"}).status_code == 422


def test_report_refuses_more_than_the_export_limit(client, loaded, monkeypatch):  # AC-28
    monkeypatch.setattr(vote_stats, "EXPORT_LIMIT", 5)
    res = client.get(f"{BASE}/report", params={"format": "xlsx", "source": "vds"})
    assert res.status_code == 422 and res.json()["detail"] == "Too many rows to export; narrow the filters."


def test_item_without_decision_counts_as_no_vote(client, loaded, pg):
    from arp.db.postgres_models import VoteDecisionModel

    with transaction(pg) as s:
        item = s.scalar(select(VoteItemModel.item_id).where(VoteItemModel.description == "Ratify auditor"))
        s.query(VoteDecisionModel).filter(VoteDecisionModel.item_id == item).delete()
        assert s.scalar(select(func.count()).select_from(VoteItemModel)) == 6
    _, book = _report(client)
    total = {r[0]: r for r in _rows(book["Summary"])[6:]}["Total"]
    assert total[1] == 6 and total[6] == 1 and total[2] == 3


def test_text_cells_cannot_start_a_formula_or_break_the_file(client, loaded, pg):  # review of PR 868
    from arp.db.postgres_models import VoteMeetingModel

    with transaction(pg) as s:
        s.query(VoteMeetingModel).update({VoteMeetingModel.country: "=1+1"})
        s.query(VoteItemModel).filter(VoteItemModel.description == "Ratify auditor").update({VoteItemModel.description: "Ratify\x0bauditor"})
    _, book = _report(client)
    rows = _rows(book["Votes"])[1:]
    assert {r[1] for r in rows} == {"'=1+1"}  # text, not a formula
    assert "Ratifyauditor" in [r[4] for r in rows]  # the control character is gone, the file opens


def test_a_fund_group_without_funds_is_refused_not_widened_to_all_funds(client, loaded):  # review of PR 868
    assert client.put(f"{BASE}/fund-groups", json=[{"name": "Empty", "fund_ids": []}]).status_code == 200
    res = client.get(f"{BASE}/report", params={"format": "xlsx", "group": "Empty"})
    assert res.status_code == 422 and "no funds" in res.json()["detail"]
