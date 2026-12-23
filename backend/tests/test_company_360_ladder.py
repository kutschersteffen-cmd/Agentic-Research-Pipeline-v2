"""Spec company-360, slice 1: one ladder of six escalation stages, its log and the items an escalation names."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text

from arp.domains.stewardiq.desk import engagement_actions as act
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_desk_engagements import DESK, TODAY, _stored, call, one  # noqa: F401
from tests.test_engagement_list import desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401

SOON = datetime.now(UTC) + timedelta(days=30)


def _sql(dsn: str, sql: str, **params):
    with create_engine(dsn).begin() as conn:
        result = conn.execute(text(sql), params)
        return result.mappings().all() if result.returns_rows else []


def _meeting(dsn: str, meeting_id: str, company: str | None, when: datetime = SOON, proponents=("issuer", "issuer")) -> list[str]:
    _sql(dsn, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, issuer_name, meeting_date) VALUES (:m, 'test', :c, 'x', :d)",
         m=meeting_id, c=company, d=when)
    for n, proponent in enumerate(proponents, start=1):
        _sql(dsn, "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) "
                  "VALUES (:i, 'test', :m, :n, 'Item', '{}', :p)", i=f"{meeting_id}-{n}", m=meeting_id, n=str(n), p=proponent)
    return [f"{meeting_id}-{n}" for n in range(1, len(proponents) + 1)]


def _set_more(dsn: str, engagement_id: str, more: dict) -> None:
    _sql(dsn, "UPDATE stw_engagements SET extension_metadata = CAST(:m AS jsonb) WHERE engagement_id = :e", m=json.dumps(more), e=engagement_id)


def _links(dsn: str, engagement_id: str):
    return _sql(dsn, """SELECT l.vote_item_id, l.link_type, l.link_note FROM stw_objective_vote_links l
                        JOIN stw_objectives o ON o.objective_id = l.objective_id WHERE o.engagement_id = :e ORDER BY 1""", e=engagement_id)


@needs_pg
def test_the_stage_is_raised_and_never_lowered(db, one):  # noqa: F811  # AC-1 to AC-4, AC-95
    assert one()["escalation_stage"] == "private_engagement"
    page = one("POST", "/escalate", step="written_escalation_to_board", reason="No reply")
    assert page["escalation_stage"] == "written_escalation_to_board"
    assert [(s["step"], s["reason"]) for s in page["escalation"]] == [("written_escalation_to_board", "No reply")]
    for step in ("written_escalation_to_board", "private_engagement"):
        assert one("POST", "/escalate", 409, step=step, reason="R")["detail"] == "This step is not above the current one."
    one("POST", "/escalate", step="public_statement", reason="R")
    assert _stored(db, one.id)["escalation_stage"] == "public_statement"


@needs_pg
def test_a_closed_engagement_cannot_escalate(db, one):  # noqa: F811  # AC-95
    _sql(db, "UPDATE stw_engagements SET status = 'resolved' WHERE engagement_id = :e", e=one.id)
    assert one("POST", "/escalate", 409, step="written_escalation_to_board", reason="R")["detail"] == "This engagement is closed."


@needs_pg
def test_old_steps_are_read_not_rewritten(db, one):  # noqa: F811  # AC-5 to AC-8
    one("POST", "/escalate", 422, step="letter_to_chair", reason="R")
    old = [{"step": "letter_to_chair", "reason": "A", "at": "2026-01-02T00:00:00+00:00", "by": "x"},
           {"step": "recommend_vote_against", "reason": "B", "at": "2026-02-02T00:00:00+00:00", "by": "x"}]
    _set_more(db, one.id, {"escalation": old, "purpose": "change", "theme_id": "transition"})
    page = one()
    assert [s["step"] for s in page["escalation"]] == ["escalation_to_chair", "vote_against_management"]
    assert page["escalation_stage"] == "vote_against_management"
    assert _stored(db, one.id)["extension_metadata"]["escalation"] == old
    only_old = [{"step": s, "reason": "R", "at": "2026-01-02T00:00:00+00:00", "by": "x"} for s in ("call_with_pm", "join_investors", "propose_reduce")]
    _set_more(db, one.id, {"escalation": only_old, "purpose": "change", "theme_id": "transition"})
    page = one()
    assert (page["escalation"], page["escalation_stage"]) == ([], "private_engagement")


@needs_pg
def test_the_older_route_adds_to_the_log_and_never_lowers(db, client, one, x):  # noqa: F811  # AC-8, AC-83
    company_id = _stored(db, one.id)["company_id"]
    route = f"/api/engagement/records/{company_id}/issues/{one.id}/escalate"
    headers = {"Authorization": "Bearer t_monitor1"}
    assert client.post(route, headers=headers, json={"stage": "escalation_to_chair", "reason": "Older route"}).status_code == 200
    page = one()
    assert [(s["step"], s["reason"]) for s in page["escalation"]] == [("escalation_to_chair", "Older route")]
    assert client.post(route, headers=headers, json={"stage": "written_escalation_to_board", "reason": "Lower"}).status_code == 200
    assert one()["escalation_stage"] == "escalation_to_chair"


@needs_pg
def test_the_owner_defaults_to_the_lead(db, one):  # noqa: F811  # AC-9
    assert one("POST", "/escalate", step="written_escalation_to_board", reason="R")["escalation"][0]["owner"] == "S. Lead"
    assert one("POST", "/escalate", step="escalation_to_chair", reason="R", owner="A. Roe")["escalation"][1]["owner"] == "A. Roe"


@needs_pg
def test_items_get_a_warning_and_the_meeting_is_logged(db, one, x):  # noqa: F811  # AC-10
    i1, i2 = _meeting(db, "M1", x)
    page = one("POST", "/escalate", step="vote_against_management", reason="No plan", meeting_id="M1", against_item_ids=[i1])
    assert [(r["vote_item_id"], r["link_type"], r["link_note"]) for r in _links(db, one.id)] == [(i1, "conditional_warning", "No plan")]
    meeting = page["escalation"][0]["meeting"]
    assert (meeting["meeting_id"], meeting["date"]) == ("M1", SOON.date().isoformat())
    assert i2 not in {r["vote_item_id"] for r in _links(db, one.id)}


@needs_pg
def test_a_link_is_replaced_by_a_warning_unless_it_is_a_review(db, one, x):  # noqa: F811
    i1, i2 = _meeting(db, "M1", x)
    goal = _sql(db, "SELECT objective_id FROM stw_objectives WHERE engagement_id = :e", e=one.id)[0]["objective_id"]
    for item, kind in ((i1, "alignment_check"), (i2, "historical_context")):
        _sql(db, "INSERT INTO stw_objective_vote_links VALUES (:o, :i, :k, 'old', now())", o=goal, i=item, k=kind)
    one("POST", "/escalate", step="vote_against_management", reason="New", meeting_id="M1", against_item_ids=[i1, i2])
    assert [(r["vote_item_id"], r["link_type"], r["link_note"]) for r in _links(db, one.id)] == [
        (i1, "conditional_warning", "New"), (i2, "historical_context", "old")]


@needs_pg
def test_what_cannot_be_voted_against_is_refused(db, one, x, y):  # noqa: F811  # AC-11, AC-12
    i1, shareholder = _meeting(db, "M1", x, proponents=("issuer", "shareholder"))
    (other,) = _meeting(db, "M2", x, proponents=("issuer",))
    _meeting(db, "M3", y, proponents=("issuer",))
    _meeting(db, "M4", x, when=datetime.now(UTC) - timedelta(days=2), proponents=("issuer",))
    bad = [
        dict(step="escalation_to_chair", meeting_id="M1", against_item_ids=[i1]),
        dict(step="vote_against_management", against_item_ids=[i1]),
        dict(step="vote_against_management", meeting_id="M1", against_item_ids=[other]),
        dict(step="vote_against_management", meeting_id="M1", against_item_ids=[shareholder]),
        dict(step="vote_against_management", meeting_id="M4")]
    for body in bad:
        one("POST", "/escalate", 422, reason="R", **body)
    assert one("POST", "/escalate", 404, step="vote_against_management", reason="R", meeting_id="M3")["detail"] == "Meeting not found."
    page = one()
    assert (page["escalation"], _links(db, one.id)) == ([], [])


@needs_pg
def test_items_need_an_objective(db, call, x):  # noqa: F811  # AC-13
    started = call("POST", status=201, company_uuid=x, purpose="information", theme_id="transition", question="Why?", lead="S. Lead")
    (item,) = _meeting(db, "M1", x, proponents=("issuer",))
    path = f"/{started['engagement_id']}/escalate"
    body = dict(step="vote_against_management", reason="R", meeting_id="M1", against_item_ids=[item])
    assert call("POST", path, 409, **body)["detail"] == "Set an objective first."
    assert call("GET", f"/{started['engagement_id']}")["escalation_stage"] == "private_engagement"


@needs_pg
def test_nothing_is_stored_when_the_links_fail(db, one, x, monkeypatch):  # noqa: F811  # AC-20
    (item,) = _meeting(db, "M1", x, proponents=("issuer",))
    monkeypatch.setattr(act, "_link_items", lambda *a: (_ for _ in ()).throw(RuntimeError("no")))
    with pytest.raises(RuntimeError):
        act.Desk(PostgresEngagementStore(db), "t").escalate(
            one.id, act.EscalateIn(step="vote_against_management", reason="R", meeting_id="M1", against_item_ids=[item]))
    stored = _stored(db, one.id)
    assert stored["escalation_stage"] in (None, "private_engagement") and "escalation" not in (stored["extension_metadata"] or {})
    assert _sql(db, "SELECT 1 FROM stw_transitions WHERE engagement_id = :e AND kind = 'escalation'", e=one.id) == []


@needs_pg
def test_a_joint_engagement_is_no_escalation(db, one):  # noqa: F811  # AC-14
    one("POST", "/joint", investors=[{"name": "Investor A", "role": "supports"}], our_role="lead")
    page = one()
    assert (page["escalation"], page["escalation_stage"]) == ([], "private_engagement")
