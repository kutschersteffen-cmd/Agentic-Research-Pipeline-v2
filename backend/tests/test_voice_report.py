"""Spec voice-influence, slice 4: the VOICE influence report of a client and its three files, on Postgres."""

from __future__ import annotations

import io

import pymupdf
import pytest
from openpyxl import load_workbook
from pptx import Presentation

from tests.test_desk_reports import _name, _step
from tests.test_engagement_list import ANALYST, MONITOR, _held, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401
from tests.test_voice_influence import OneGoal, _end, api, day, g3, goal  # noqa: F401

pytestmark = needs_pg
APPROVER = {"Authorization": "Bearer t_approver1"}
YEAR = int(day(1000)[:4])
FIR = "Reporting carried out in accordance with the FIR – engagement assessment method VOICE."


@pytest.fixture
def reports(desk, client):  # noqa: F811
    def call(method: str, path: str, status: int = 200, user=MONITOR, **more):
        r = client.request(method, f"/api/engagement/desk{path}", headers=user, **more)
        assert r.status_code == status, r.text
        return r.json()

    return call


@pytest.fixture
def closed(db, g3, api, client, x, y):  # noqa: F811
    """A goal at level 3 of the held Company X, closed today; the goal of Company Y is not held."""
    _held(db, x, 2_000_000)
    _end(db, g3, "achieved")
    _end(db, OneGoal(api, client, y))
    _sql(db, "UPDATE companies SET sector = 'Steel' WHERE id = :x", x=x)
    return g3


def _new(reports, status: int = 201, user=MONITOR, **more) -> dict:
    return reports("POST", "/reports", status, user, json={"kind": "voice", "year": YEAR, "portfolio_ids": ["p1"], **more})


def _see(reports, report: dict) -> dict:
    return reports("GET", f"/reports/{report['id']}")


def _words(data: bytes, fmt: str) -> str:
    if fmt == "xlsx":
        return "\n".join(str(v) for row in load_workbook(io.BytesIO(data)).active.iter_rows(values_only=True) for v in row if v is not None)
    if fmt == "pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            return " ".join("".join(page.get_text() for page in pdf).split())
    shapes = [s for slide in Presentation(io.BytesIO(data)).slides for s in slide.shapes]
    cells = [c.text for s in shapes if s.has_table for row in s.table.rows for c in row.cells]
    return "\n".join([s.text_frame.text for s in shapes if s.has_text_frame] + cells)


def _file(client, report: dict, fmt: str, status: int = 200) -> bytes:  # noqa: F811
    r = client.get(f"/api/engagement/desk/reports/{report['id']}/file?format={fmt}", headers=MONITOR)
    assert r.status_code == status, r.text
    return r.content


def test_the_report_holds_the_closed_goals_of_its_portfolios(closed, reports):  # AC-57, AC-58
    report = _new(reports)
    assert (report["title"], report["audience"], report["open_points"], report["sections"]) == (f"VOICE influence report {YEAR}", "Fund One", [], [])
    voice = report["voice"]
    [goal] = voice["goals"]  # noqa: F811
    assert (goal["level"], goal["level_name"], goal["voice_class"], goal["result"], goal["contacts"]) == ("3", "3 Probable", "Contributory", "reached", 3)
    assert (goal["company"], goal["named"], goal["goal"], voice["unnamed"], voice["open_goals"]) == ("Steel company", False, "Set a target", 1, [])
    assert [s["shows"] for s in goal["sources"]] == ["Change"] and "example.org" not in goal["sources"][0]["source"]
    assert _new(reports, 403, ANALYST) == {"detail": "You may not see holdings."}
    _new(reports, 422, portfolio_ids=[])
    assert _new(reports, year=YEAR - 1)["voice"]["goals"] == []


def test_an_open_goal_is_listed_without_a_level(closed, db, reports):  # noqa: F811
    _sql(db, "UPDATE stw_objectives SET status = 'open', closed_at = NULL, result = NULL WHERE objective_id = :o", o=closed.id)
    voice = _new(reports)["voice"]
    assert (voice["goals"], [g["goal"] for g in voice["open_goals"]], "level" in voice["open_goals"][0]) == ([], ["Set a target"], False)


def test_the_order_does_not_give_a_name_away(closed, db, reports, api, client, y):  # noqa: F811
    other = OneGoal(api, client, y, "nature")
    _held(db, y, 1_000_000)
    _end(db, other)
    _name(db, other.engagement, "named")
    assert [g["company"] for g in _new(reports)["voice"]["goals"]] == ["Company Y", "Power & Utilities company", "Steel company"]


def test_the_words_without_a_request_and_a_sector(closed, db, reports):  # noqa: F811
    request = next(r for r in closed.see()["records"] if r["kind"] == "request")
    closed.act("POST", f"/records/{request['id']}/exclude", reason="Wrong")
    _sql(db, "UPDATE companies SET sector = NULL")
    [goal] = _new(reports)["voice"]["goals"]  # noqa: F811
    assert (goal["company"], goal["goal"], goal["goal_type"], goal["voice_class"]) == ("A company", "Goal on Transition", None, None)


def test_a_goal_of_an_engagement_without_a_theme(db, reports, api, client, x):  # noqa: F811
    one = OneGoal(api, client, x, "individual")
    _held(db, x, 2_000_000)
    _end(db, one)
    assert [g["goal"] for g in _new(reports)["voice"]["goals"]] == ["Individual goal"]


def test_a_start_date_of_the_engagement_says_so(closed, db, reports, client):  # noqa: F811
    _sql(db, "UPDATE stw_objectives SET started_at = :d WHERE objective_id = :o", d="2026-03-02", o=closed.id)
    _sql(db, "UPDATE stw_engagements SET started_at = :d WHERE engagement_id = :e", d="2026-02-01", e=closed.engagement)
    before, report = closed.see(), _new(reports)
    assert "2 Mar 2026" in (own := _words(_file(client, report, "xlsx"), "xlsx")) and "(engagement)" not in own
    _sql(db, "UPDATE stw_objectives SET started_at = NULL WHERE objective_id = :o", o=closed.id)
    [goal] = _see(reports, report)["voice"]["goals"]  # noqa: F811
    assert (goal["started_on"], goal["started_with_engagement"]) == ("2026-02-01", True)
    assert "1 Feb 2026 (engagement)" in _words(_file(client, report, "xlsx"), "xlsx")
    assert (closed.see()["level"], closed.see()["tests"]) == (before["level"], before["tests"])
    _sql(db, "UPDATE stw_engagements SET started_at = NULL WHERE engagement_id = :e", e=closed.engagement)
    [goal] = _see(reports, report)["voice"]["goals"]
    assert (goal["started_on"], goal["started_with_engagement"]) == (None, False)


@pytest.mark.parametrize("fmt", ["pdf", "pptx", "xlsx"])
def test_the_files_name_a_company_only_when_it_is_cleared(closed, db, reports, client, fmt):  # noqa: F811  # AC-59, AC-60, AC-61
    report = _new(reports)
    _file(client, report, "docx", 422)
    unnamed = _words(_file(client, report, fmt), fmt)
    assert "Company X" not in unnamed and "example.org" not in unnamed and "Steel company" in unnamed
    _name(db, closed.engagement, "named")
    named = _words(_file(client, report, fmt), fmt)
    for text in ("Company X", "3 Probable", "Contributory", FIR, "Draft", "1 goal was closed", "example.org"):
        assert text in named
    assert ("FIR reporting fields" in named) == (fmt == "xlsx") and ("Goals by class" in named) == (fmt == "pptx")


def test_the_files_of_a_year_without_goals(closed, reports, client):  # noqa: F811
    report = _new(reports, year=YEAR - 2)
    for fmt in ("pptx", "xlsx"):
        assert "No goal was closed in the year." in _words(_file(client, report, fmt), fmt)


def test_the_reader_and_the_approver_see_the_same(closed, db, reports):  # noqa: F811  # AC-62, AC-63
    _name(db, closed.engagement, "named")
    read = _step(reports, _new(reports), "review", user=MONITOR)
    record = next(r for r in closed.see()["records"] if r["kind"] == "change")
    closed.act("POST", f"/records/{record['id']}/exclude", reason="Wrong year")
    assert _see(reports, read)["voice"] == read["voice"] and read["voice"]["goals"][0]["level"] == "3"
    _name(db, closed.engagement, "anonymous")
    refused = reports("POST", f"/reports/{read['id']}/approve", 409, {**APPROVER}, json={"version": read["version"]})
    assert refused == {"detail": "What may be shown of a case study changed since this report was sent. Send it back."}


def test_it_has_no_case_studies(closed, reports):
    report = _new(reports)
    reports("PUT", f"/reports/{report['id']}", 422, json={"version": report["version"], "case_studies": [{"engagement_id": closed.engagement}]})
