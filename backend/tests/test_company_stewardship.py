"""Spec company-stewardship-page, slice 1: `GET /api/stewardship/issuers/{uuid}/stewardship`."""

from __future__ import annotations

import json
import uuid

import pytest

from arp.domains.stewardiq.company_stewardship import theme_name
from arp.stewardship.programmes import ProgrammeLog
from tests.test_stewardiq_war_room import BASE, _company, _engagement, _event, _sql, client, db, needs_pg  # noqa: F401

ISIN = "DE000TEST0001"
STW = f"isin_{ISIN}"


@pytest.fixture
def company(db):  # noqa: F811
    return _company(db, isin=ISIN)


def _page(client, company: str) -> dict:  # noqa: F811
    r = client.get(f"{BASE}/{company}/stewardship")
    assert r.status_code == 200, r.text
    return r.json()


def _insert(dsn: str, table: str, **cols) -> None:
    cols = {"source": "test", **cols}
    names, values = ", ".join(cols), ", ".join(f"CAST(:{k} AS jsonb)" if k == "extension_metadata" else f":{k}" for k in cols)
    _sql(dsn, f"INSERT INTO {table} ({names}) VALUES ({values})", **cols)


def _confirm(dsn: str, programme: str, company: str) -> None:
    log = ProgrammeLog(dsn)
    log._mutate(lambda *_: ([{"event": "proposed", "programme_id": programme, "issuer_id": company}], None), "A. Test")
    log._mutate(lambda *_: ([{"event": "confirmed", "programme_id": programme, "issuer_id": company}], None), "A. Test")


def test_theme_name_prefers_the_reporting_theme():
    assert theme_name("board_pay", None) == "Board pay"
    assert theme_name("AI use", "unknown") == "AI use"
    assert theme_name("x", "human_capital") == "Human Capital Management"
    assert theme_name(None, None) == "No theme"


@needs_pg
def test_a_step_has_the_day_it_was_reached_first(db, client, company):  # noqa: F811  # AC-1, AC-2
    _engagement(db, "e1", STW, company, theme="board_pay", milestone_stage="response_received", status="open")
    for n, (stage, day) in enumerate([("contacted", "2026-03-11"), ("dialogue_opened", "2026-05-02"), ("response_received", "2026-06-01")]):
        _insert(db, "stw_transitions", transition_id=f"t{n}", engagement_id="e1", kind="milestone", stage=stage, changed_at=f"{day}T00:30:00+00:00")
    e = _page(client, company)["engagements"][0]
    assert (e["theme"], e["step"], e["open"]) == ("Board pay", "Acknowledged", True)
    assert [(s["name"], s["date"]) for s in e["steps"]] == [
        ("Goal set", None), ("Contacted", "2026-03-11"), ("Acknowledged", "2026-05-02"), ("Promised", None), ("Delivered", None)]


@needs_pg
def test_only_active_objectives_and_open_promises_are_listed(db, client, company):  # noqa: F811  # AC-3, AC-11, AC-12
    _engagement(db, "e1", STW, company, theme="Transition", status="stalled")
    _sql(db, "UPDATE stw_engagements SET extension_metadata = '{\"next_step\": {\"text\": \"Call\", \"due\": \"2026-12-01\"}}'")
    _insert(db, "stw_objectives", objective_id="o1", engagement_id="e1", status="in_progress", started_at="2026-02-01", target_date="2027-05-05", proof_statement="Plan")
    _insert(db, "stw_objectives", objective_id="o2", engagement_id="e1", status="closed", started_at="2025-02-01")
    _insert(db, "stw_objectives", objective_id="o3", engagement_id="e1", status="in_progress", objective_status="Closed - Achieved")
    _insert(db, "stw_commitments", commitment_id="c1", engagement_id="e1", text="Plan in spring", status="Monitoring", made_at="2026-09-24", target_date="2027-03-31")
    _insert(db, "stw_commitments", commitment_id="c2", engagement_id="e1", text="Done", status="verified")
    e = _page(client, company)["engagements"][0]
    assert [(o["objective_id"], o["target_date"], o["measured_by"]) for o in e["objectives"]] == [("o1", "2027-05-05", "Plan")]
    assert e["steps"][0]["date"] == "2025-02-01"
    assert [(p["commitment_id"], p["made_at"], p["due"]) for p in e["promises"]] == [("c1", "2026-09-24", "2027-03-31")]
    assert e["next_step"] == {"text": "Call", "due": "2026-12-01"}


@needs_pg
def test_a_closed_engagement_keeps_its_contacts_but_no_objective(db, client, company):  # noqa: F811
    _engagement(db, "e1", STW, company, theme="Pay", status="closed")
    _insert(db, "stw_objectives", objective_id="o1", engagement_id="e1", status="in_progress")
    _insert(db, "stw_activities", activity_id="a1", engagement_id="e1", type="call")
    page = _page(client, company)
    assert (page["engagements"][0]["open"], page["engagements"][0]["objectives"]) == (False, [])
    assert [c["contact_id"] for c in page["contacts"]] == ["a1"]


@needs_pg
def test_contacts_come_newest_first_with_kind_and_details(db, client, company):  # noqa: F811  # AC-4, AC-21
    _engagement(db, "e1", STW, company, theme="Pay", status="open")
    details = {"contact": {"title": "Call with IR", "notes": "one\ntwo", "points": [{"question": "Q1", "answer": "A1"}, {"question": "Q2"}]}}
    for aid, day, activity_type, type_ in [
        ("a1", "2026-01-01", "agm_intervention", "meeting"), ("a2", "2026-01-02", "email", "other"),
        ("a3", "2026-01-03", "resolution_filed", "other"), ("a4", None, None, "call"),
    ]:
        _insert(db, "stw_activities", activity_id=aid, engagement_id="e1", occurred_at=day, activity_type=activity_type, type=type_,
                extension_metadata=json.dumps(details if aid == "a2" else {}))
    contacts = _page(client, company)["contacts"]
    assert [(c["contact_id"], c["kind"], c["answered"]) for c in contacts] == [
        ("a3", "other", False), ("a2", "email", False), ("a1", "shareholder_meeting", False), ("a4", "call", True)]
    assert (contacts[1]["title"], contacts[1]["notes"]) == ("Call with IR", "one\ntwo")
    assert contacts[1]["points"] == [{"question": "Q1", "answer": "A1"}, {"question": "Q2", "answer": None}]
    assert contacts[0]["points"] == []


@needs_pg
def test_programmes_are_the_enrolled_and_the_confirmed(db, client, company):  # noqa: F811  # AC-5, AC-6, AC-7
    ProgrammeLog(db)._mutate(lambda *_: ([{"event": "proposed", "programme_id": "nature", "issuer_id": company}], None), "A. Test")
    assert _page(client, company)["programmes"] == []
    _confirm(db, "climate", company)
    assert _page(client, company)["programmes"] == [{"programme_id": "climate", "label": "Climate", "covered": False}]
    _engagement(db, "e1", STW, company, theme="x", fir_theme="climate_mitigation", status="open")
    _event(db, company, "ev1", "climate", "INCLUDE", "2026-01-01")
    assert _page(client, company)["programmes"] == [{"programme_id": "climate", "label": "Climate", "covered": True}]


@needs_pg
def test_a_programme_only_the_log_knows_is_covered_by_name(db, client, company):  # noqa: F811  # AC-72
    ProgrammeLog(db).create("Water", "A. Test")
    _confirm(db, "water", company)
    assert _page(client, company)["programmes"][0] == {"programme_id": "water", "label": "Water", "covered": False}
    _engagement(db, "e1", STW, company, theme="water", status="open")
    assert _page(client, company)["programmes"][0]["covered"] is True


@needs_pg
def test_bad_and_unknown_company(db, client):  # noqa: F811  # AC-8
    assert client.get(f"{BASE}/not-a-uuid/stewardship").status_code == 422
    assert client.get(f"{BASE}/{uuid.uuid4()}/stewardship").status_code == 404
