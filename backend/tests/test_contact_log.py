"""Spec company-stewardship-page, slice 2: setting an objective and logging a contact."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_company_stewardship import STW, _insert, _page, company  # noqa: F401
from tests.test_stewardiq_war_room import _company, _engagement, _sql, client, db, needs_pg  # noqa: F401

pytestmark = needs_pg
CALL = {"engagement_id": "e1", "kind": "call", "date": "2026-05-02", "title": "Call with IR", "summary": "They plan it."}


def _post(client, company, what, **body):  # noqa: F811
    return client.post(f"/api/engagement/companies/{company}/{what}", json=body)


@pytest.fixture
def e1(db, company):  # noqa: F811
    _engagement(db, "e1", STW, company, theme="board_pay", status="open", milestone_stage="identified")
    return company


def _step(client, company) -> tuple:  # noqa: F811
    e = _page(client, company)["engagements"][0]
    return e["step"], {s["name"]: s["date"] for s in e["steps"]}


def test_an_objective_starts_the_engagement_once(client, company):  # noqa: F811  # AC-30, AC-31
    first = _post(client, company, "objectives", theme="Nature", description="Publish water use", target_date="2027-12-31",
                  measured_by="Report", next_step="First letter", next_step_due="2027-01-19")
    assert first.status_code == 201, first.text
    second = _post(client, company, "objectives", theme="nature", description="Restore land", target_date="2028-12-31")
    assert second.json()["engagement_id"] == first.json()["engagement_id"]
    [e] = _page(client, company)["engagements"]
    assert (e["theme"], e["step"], e["next_step"]) == ("Nature", "Goal set", {"text": "First letter", "due": "2027-01-19"})
    assert [(o["description"], o["target_date"], o["measured_by"]) for o in e["objectives"]] == [
        ("Publish water use", "2027-12-31", "Report"), ("Restore land", "2028-12-31", None)]


def test_the_shown_theme_name_finds_the_engagement(client, e1):  # noqa: F811  # AC-59
    r = _post(client, e1, "objectives", theme="Board pay", description="x", target_date="2027-12-31")
    assert r.json()["engagement_id"] == "e1"


@pytest.mark.parametrize(("body", "step", "stage"), [
    ({"kind": "letter"}, "Contacted", "contacted"),  # AC-32
    ({"kind": "letter", "answered": True}, "Acknowledged", "response_received"),  # AC-33
    ({"kind": "shareholder_meeting"}, "Contacted", "contacted"),
    ({"kind": "meeting"}, "Acknowledged", "dialogue_opened"),
    ({"kind": "letter", "promise": {"text": "Plan"}}, "Promised", "commitment_made"),  # AC-52
])
def test_a_contact_moves_the_step_and_dates_it(db, client, e1, body, step, stage):  # noqa: F811
    r = _post(client, e1, "contacts", **{**CALL, **body})
    assert r.status_code == 201, r.text
    now, dates = _step(client, e1)
    assert (now, dates[step]) == (step, "2026-05-02")  # AC-53
    assert _sql(db, "SELECT milestone_stage FROM stw_engagements WHERE engagement_id = 'e1'") == stage
    [c] = _page(client, e1)["contacts"]
    assert (c["contact_id"], c["kind"], c["step_before"], c["step_after"]) == (r.json()["contact_id"], body["kind"], "Goal set", step)
    assert c["answered"] is (step != "Contacted")


def test_everything_typed_is_shown_again(client, e1):  # noqa: F811  # AC-34, AC-40
    typed = {"with_whom": "Jane Roe", "notes": " one\n\ntwo ", "place": "Phone", "minutes": 40, "our_side": "M. Test", "sent_text": None,
             "points": [{"question": "Q1", "answer": "A1"}, {"question": "Q2", "answer": None}]}
    r = _post(client, e1, "contacts", **CALL, **typed, promise={"text": "Plan in spring", "due": "2027-03-31"}, next_step={"text": "Wait"})
    page = _page(client, e1)
    assert {k: page["contacts"][0][k] for k in typed} == typed
    assert page["contacts"][0]["logged_by"]
    [p] = page["engagements"][0]["promises"]
    assert (p["text"], p["made_at"], p["due"], p["contact_id"]) == ("Plan in spring", "2026-05-02", "2027-03-31", r.json()["contact_id"])
    assert page["engagements"][0]["next_step"] == {"text": "Wait", "due": None}


def test_a_later_letter_changes_neither_step_nor_next_step(client, e1):  # noqa: F811  # AC-35, AC-36
    _post(client, e1, "contacts", **CALL, promise={"text": "Plan"}, next_step={"text": "Call", "due": "2027-02-01"})
    _post(client, e1, "contacts", **{**CALL, "kind": "letter", "date": "2026-06-01"})
    page = _page(client, e1)
    assert (page["engagements"][0]["step"], page["engagements"][0]["next_step"]) == ("Promised", {"text": "Call", "due": "2027-02-01"})
    assert (page["contacts"][0]["step_before"], page["contacts"][0]["step_after"]) == (None, None)


@pytest.mark.parametrize("wrong", [
    {"date": (datetime.now(UTC) + timedelta(days=2)).date().isoformat()}, {"date": "soon"}, {"title": " "}, {"summary": ""},
    {"kind": "fax"}, {"minutes": 0}, {"promise": {"text": " "}}])
def test_a_wrong_contact_is_refused(client, e1, wrong):  # noqa: F811  # AC-57
    assert _post(client, e1, "contacts", **{**CALL, **wrong}).status_code == 422
    assert _page(client, e1)["contacts"] == []


def test_a_wrong_objective_opens_no_engagement(client, company):  # noqa: F811  # AC-38
    for wrong in ({"description": " ", "target_date": "2027-12-31"}, {"description": "x", "target_date": "soon"}):
        assert _post(client, company, "objectives", theme="Nature", **wrong).status_code == 422
    assert _page(client, company)["engagements"] == []


def test_unknown_company_foreign_and_closed_engagement(db, client, e1):  # noqa: F811  # AC-54, AC-55, AC-56
    other = _company(db, name="Other", isin=None)
    objective = {"theme": "x", "description": "x", "target_date": "2027-12-31", "engagement_id": "e1"}
    assert _post(client, "9b2b3e52-0000-4000-8000-000000000000", "contacts", **CALL).status_code == 404
    assert _post(client, other, "contacts", **CALL).status_code == 404
    assert _post(client, other, "objectives", **objective).status_code == 404
    for status in ("'closed'", "NULL"):  # one without a status counts as closed, as on the page
        _sql(db, f"UPDATE stw_engagements SET status = {status}")
        for what, body in (("contacts", CALL), ("objectives", objective)):
            r = _post(client, e1, what, **body)
            assert (r.status_code, r.json()["detail"]) == (409, "This engagement is closed.")
    _sql(db, "UPDATE stw_engagements SET status = 'stalled'")
    assert _post(client, e1, "contacts", **CALL).status_code == 201


def test_a_failed_promise_leaves_nothing_behind(client, e1, monkeypatch):  # noqa: F811  # AC-45
    def fail(*_, **__):
        raise RuntimeError("disk full")

    monkeypatch.setattr(PostgresEngagementStore, "add_commitment", fail)
    with pytest.raises(RuntimeError):
        _post(client, e1, "contacts", **CALL, promise={"text": "Plan"}, next_step={"text": "Call"})
    page = _page(client, e1)
    assert (page["contacts"], page["engagements"][0]["step"], page["engagements"][0]["next_step"]) == ([], "Goal set", None)


def test_a_viewer_cannot_write(client, e1, monkeypatch):  # noqa: F811  # AC-37, AC-58
    from arp.api.auth import Principal, authorize, current_user
    from arp.api.main import app

    monkeypatch.delitem(app.dependency_overrides, authorize)
    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: Principal(user_id="v", name="v", role="viewer"))
    assert _post(client, e1, "contacts", **CALL).status_code == 403
    assert _post(client, e1, "objectives", theme="x", description="x", target_date="2027-12-31").status_code == 403
