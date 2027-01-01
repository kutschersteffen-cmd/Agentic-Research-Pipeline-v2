"""Spec engagement-desk, slice 8: the reports of the desk, their open points, approval and files."""

from __future__ import annotations

import io
from datetime import timedelta
from types import SimpleNamespace

import pytest
from docx import Document
from openpyxl import load_workbook

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.case_studies.content import mention
from arp.domains.stewardiq.case_studies.document import new_doc
from arp.domains.stewardiq.case_studies.store import NAMESPACE as CASE_STUDIES
from tests.test_desk_engagements import TODAY, call, one  # noqa: F401
from tests.test_desk_today import _contact, api  # noqa: F401
from tests.test_engagement_list import ANALYST, VIEWER, Y0, _held, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401

APPROVER = {"Authorization": "Bearer t_approver1"}
STALE = "Someone else changed this. Reload and try again."


def _new(api, kind="uk_code", **more) -> dict:  # noqa: F811
    return api("POST", "/reports", 201, json={"kind": kind, "year": Y0, **more})


def _write(api, report: dict, status=200, **more) -> dict:  # noqa: F811
    return api("PUT", f"/reports/{report['id']}", status, json={"version": report["version"], **more})


def _filled(api, report: dict) -> dict:  # noqa: F811
    return _write(api, report, sections=[{"key": p["section"], "text": "We did."} for p in report["open_points"]])


def _drawn(report: dict) -> list[dict]:
    """What the browser sends for the charts of a report."""
    charts = report["code"]["charts"] if report["code"] else []
    return [{"chart_id": c["id"], "title": c["widget"]["title"], "columns": ["Group", "Count"], "rows": [["A", 1]]} for c in charts]


def _step(api, report: dict, step: str, status=200, user=ANALYST) -> dict:  # noqa: F811
    more = {"pictures": _drawn(report)} if step == "review" else {}
    return api("POST", f"/reports/{report['id']}/{step}", status, user=user, json={"version": report["version"], **more})


def _approved(api, report: dict) -> dict:  # noqa: F811
    return _step(api, _step(api, _filled(api, report), "review"), "approve", user=APPROVER)


def _name(dsn: str, engagement_id: str, naming: str, released: str | None = None) -> None:
    """The case study's answer to `May we name the company?`, and a release in one slot."""
    content = {"header": {"company": "Company X" if released == "named" else "A company"}, "timeline": [], "reason": "R", "goal": "G", "result": "", "next_step": ""}
    doc = new_doc() | {"naming": naming}
    if released:
        doc["released"] = {**doc["released"], released: {"content": content}}
    JsonDocumentRepo(dsn, CASE_STUDIES).put(engagement_id, doc)


@needs_pg
def test_the_figures_count_what_was_answered(db, api, one, x):  # noqa: F811  # AC-110
    before = _new(api, "icswg")["figures"]
    assert before["with_goal_and_contacts"] == {"n": 0, "of": 0, "pct": None}
    _contact(api, x, one.id)
    _contact(api, x, one.id)
    after = _new(api, "icswg")["figures"]
    assert (after["entities"], after["engagements"]) == (1, 1)
    assert after["with_goal_and_contacts"] == {"n": 1, "of": 1, "pct": 100.0}
    assert (after["by_pillar"], after["escalated"]) == ({"E": 1, "S": 0, "G": 0, "none": 0}, 0)
    assert after["steps"]["Goal set"] == 1 and after["steps"]["Delivered"] == 0


@needs_pg
def test_a_report_needs_every_section_before_it_is_read(db, api, one, x):  # noqa: F811  # AC-111
    _contact(api, x, one.id, promise={"text": "Publish the plan"})
    report = _new(api, "annual")
    assert [p["section"] for p in report["open_points"]] == ["not_succeeded", "next"]
    assert report["open_points"][1]["proposal"] == "Transition: 1 promise is open."
    assert _step(api, report, "review", 409) == {"detail": "2 points are open."}
    one_open = _write(api, report, sections=[{"key": "next", "text": "More."}])
    assert _step(api, one_open, "review", 409) == {"detail": "1 point is open."}
    assert [(r["state"], r["open_points"]) for r in api("GET", "/reports")] == [("draft", 1)]
    waits = api("GET", "/today")["waiting"][0]
    assert (waits["kind"], waits["company"], waits["text"], waits["action"], waits["report_id"]) == ("report", report["title"], "1 point is open", "Finish", report["id"])
    assert [w["kind"] for w in api("GET", "/today?scope=mine", user=ANALYST)["waiting"]] == []
    assert waits["category"] == "approvals"
    read = _step(api, _filled(api, one_open), "review")
    assert (read["state"], read["open_points"]) == ("in_review", [])


@needs_pg
def test_a_report_past_its_day_is_a_missed_timeline(db, api):  # noqa: F811  # today-categories TC-21
    for days in (-2, 0):
        _new(api, "annual", due=(TODAY + timedelta(days=days)).isoformat())
    assert [(w["category"], w["days"]) for w in api("GET", "/today")["waiting"]] == [("missed", 2), ("approvals", None)]


@needs_pg
def test_a_section_follows_the_record_until_someone_writes_it(db, api, one, x):  # noqa: F811
    def principle(report):
        return next((s["text"], s["from_record"]) for s in report["sections"] if s["key"] == "principle_3")

    report = _new(api)
    assert principle(report)[0].startswith(f"No engagement had an answer in {Y0}.")
    _contact(api, x, one.id)
    assert principle(api("GET", f"/reports/{report['id']}"))[0].startswith(f"In {Y0} we held 1 engagement with 1 company. 1 had a goal.")
    own = _write(api, report, sections=[{"key": "principle_3", "text": " Our words. "}])
    assert principle(own) == ("Our words.", False)
    assert principle(_write(api, own, sections=[{"key": "principle_3", "text": ""}]))[1] is True
    assert _write(api, own, 409) == {"detail": STALE}  # AC-150


@needs_pg
def test_an_approved_report_keeps_its_figures(db, api, one, x):  # noqa: F811  # AC-112
    report = _approved(api, _new(api))
    assert (report["state"], report["approved_by"] is not None, report["figures"]["engagements"]) == ("approved", True, 0)
    _contact(api, x, one.id)
    assert api("GET", f"/reports/{report['id']}") == report
    assert "Make a new version" in _write(api, report, 409)["detail"]
    assert list(report["figures"]["steps"]) == ["Goal set", "Contacted", "Acknowledged", "Promised", "Delivered"]
    copy = api("POST", f"/reports/{report['id']}/new-version", 201, user=ANALYST)
    assert (copy["state"], copy["version"], copy["figures"]["engagements"], copy["open_points"]) == ("draft", 1, 1, [])
    assert set(report["authors"]) < set(copy["authors"])
    assert api("GET", f"/reports/{report['id']}") == report


@needs_pg
def test_the_approver_approves_what_the_reader_read(db, api, one, x):  # noqa: F811
    _name(db, one.id, "anonymous", released="anonymous")
    report = _step(api, _write(api, _filled(api, _new(api)), case_studies=[{"engagement_id": one.id}]), "review")
    _contact(api, x, one.id)
    assert api("GET", f"/reports/{report['id']}")["figures"]["engagements"] == 0
    _name(db, one.id, "anonymous")  # the release is taken back
    assert "Send it back" in _step(api, report, "approve", 409, user=APPROVER)["detail"]
    back = api("POST", f"/reports/{report['id']}/send-back", json={"reason": "Changed"})
    assert (back["figures"]["engagements"], len(back["open_points"])) == (1, 1)
    _name(db, one.id, "anonymous", released="anonymous")
    approved = _step(api, _step(api, back, "review"), "approve", user=APPROVER)
    assert (approved["state"], approved["figures"]["engagements"]) == ("approved", 1)


@needs_pg
def test_a_year_without_engagements(db, api, one, x):  # noqa: F811
    _contact(api, x, one.id, promise={"text": "Publish the plan"})
    report = api("POST", "/reports", 201, json={"kind": "annual", "year": Y0 - 2})
    assert [(p["section"], p["proposal"]) for p in report["open_points"]] == [("not_succeeded", None), ("next", None)]
    assert api("GET", "/reports")[0]["open_points"] == 2


@needs_pg
def test_only_a_draft_can_be_deleted(db, api, client):  # noqa: F811
    draft, kept = _new(api), _approved(api, _new(api))
    api("DELETE", f"/reports/{draft['id']}", 403, user=VIEWER)
    assert client.delete(f"/api/engagement/desk/reports/{draft['id']}", headers=ANALYST).status_code == 204
    api("DELETE", f"/reports/{draft['id']}", 404)
    api("DELETE", f"/reports/{kept['id']}", 409)
    assert [r["id"] for r in api("GET", "/reports")] == [kept["id"]]


@pytest.mark.parametrize(("text", "found"), [
    ("Our target for 2030", None), ("We met Target twice", "Target"), ("the general motors plan", "general motors")])
def test_a_name_that_is_also_a_word(text, found):
    company = SimpleNamespace(names=("Target Corp", "General Motors"), identifiers=())
    assert mention(text, company) == found


@needs_pg
def test_who_may_approve(db, api):  # noqa: F811
    new = api("POST", "/reports", 201, user=APPROVER, json={"kind": "uk_code", "year": Y0})
    by_approver = _filled(api, new)
    reading = _step(api, by_approver, "review")
    _step(api, reading, "approve", 403)  # not an approver
    _step(api, reading, "approve", 403, user=APPROVER)  # the author
    back = api("POST", f"/reports/{reading['id']}/send-back", json={"reason": "Check the year"})
    assert (back["state"], back["sent_back"]) == ("draft", "Check the year")
    again = _step(api, back, "review")
    api("PUT", "/settings", user=APPROVER, json={"version": 0, "no_reply_days": 60, "second_reader_reports": False})
    assert _step(api, again, "approve", user=APPROVER)["state"] == "approved"


@needs_pg
def test_a_client_report_covers_its_portfolios_and_needs_the_holdings_role(db, api, one, x):  # noqa: F811
    _contact(api, x, one.id)
    _held(db, x, 2_000_000)
    _sql(db, "INSERT INTO portfolios (portfolio_id, name, tags) VALUES ('empty', 'Fund Two', '{}')")
    body = {"kind": "client", "year": Y0, "portfolio_ids": ["p1"]}
    report = api("POST", "/reports", 201, json=body)
    assert (report["title"], report["audience"], report["figures"]["engagements"]) == (f"Client report {Y0}", "Fund One", 1)
    other = api("POST", "/reports", 201, json={**body, "portfolio_ids": ["empty"]})
    assert (other["figures"]["engagements"], other["sections"][0]["text"]) == (0, f"No engagement in these portfolios had an answer in {Y0}.")
    api("POST", "/reports", 403, user=ANALYST, json=body)
    api("GET", f"/reports/{report['id']}", 403, user=VIEWER)
    assert api("GET", "/reports", user=VIEWER) == [] and len(api("GET", "/reports")) == 2
    api("POST", "/reports", 422, json={**body, "portfolio_ids": ["nope"]})
    api("POST", "/reports", 422, json={**body, "portfolio_ids": []})


@needs_pg
def test_a_case_study_must_be_released_in_the_slot_it_is_shown_in(db, api, one):  # noqa: F811
    report = _new(api, "icswg")
    _write(api, report, 422, case_studies=[{"engagement_id": "nope"}])
    _name(db, one.id, "anonymous", released="named")
    picked = _write(api, report, case_studies=[{"engagement_id": one.id}])
    assert [p["question"] for p in picked["open_points"]] == [
        "3 case studies are needed, 1 picked.", f"The case study of {picked['case_studies'][0]['company']} is not released."]
    assert "Company X" not in str(picked["open_points"])
    _name(db, one.id, "named", released="named")
    ready = api("GET", f"/reports/{report['id']}")
    assert (len(ready["open_points"]), ready["case_studies"][0]["company"]) == (1, "Company X")


def _words(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
    return "\n".join([p.text for p in doc.paragraphs] + cells)


def _file(client, report: dict, fmt: str, status=200) -> bytes:  # noqa: F811
    r = client.get(f"/api/engagement/desk/reports/{report['id']}/file?format={fmt}", headers=ANALYST)
    assert r.status_code == status, r.text
    return r.content


@needs_pg
def test_the_public_report_names_no_company_without_its_yes(db, api, client, one, x):  # noqa: F811  # AC-113
    _contact(api, x, one.id, promise={"text": "Company X publishes the plan"})
    _name(db, one.id, "anonymous", released="anonymous")
    report = _filled(api, _new(api, "annual"))
    named = _write(api, report, sections=[{"key": "next", "text": "We meet Company X again."}])
    point = {"section": "case_studies", "question": "A text names Company X, but its case study is shown without its name.", "proposal": None}
    assert named["open_points"] == [point]  # its case study is not even in the report
    assert api("GET", "/reports")[0]["open_points"] == 1
    _name(db, one.id, "named", released="anonymous")
    assert api("GET", f"/reports/{report['id']}")["open_points"] == []
    _name(db, one.id, "anonymous", released="anonymous")
    picked = _write(api, named, case_studies=[{"engagement_id": one.id}])
    assert picked["open_points"] == [point]
    clean = _write(api, picked, sections=[{"key": "next", "text": "We meet again on 3 May."}])
    text = _words(_file(client, clean, "docx"))
    assert "Company X" not in text and "Draft" in text and "We meet again on 3 May." in text and "Case study: A company" in text


@needs_pg
def test_the_files(db, api, client):  # noqa: F811
    questionnaire, code = _new(api, "icswg"), _new(api)
    _file(client, questionnaire, "docx", 422)
    _file(client, code, "xlsx", 422)
    book = load_workbook(io.BytesIO(_file(client, questionnaire, "xlsx")))
    rows = {r[0]: r[1] for sheet in book for r in sheet.iter_rows(values_only=True) if r[0] and len(r) > 1}
    assert rows["Escalated"] == 0 and rows["Their share of all engagements"] == "Not recorded"
    assert "Draft" not in _words(_file(client, _approved(api, code), "docx"))
