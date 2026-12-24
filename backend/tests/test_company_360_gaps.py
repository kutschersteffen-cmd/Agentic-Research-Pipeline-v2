"""Spec company-360, slice 3: acknowledging a vote gap (AC-65 to AC-69, AC-71, AC-93)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.test_company_360 import _gap_setup, _recommend, get, own_meeting, promise, started  # noqa: F401
from tests.test_company_360_ladder import _links, _meeting, _sql
from tests.test_desk_engagements import call, one  # noqa: F401
from tests.test_engagement_list import ANALYST, VIEWER, desk, x  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401


def acknowledge(client, x, status=201, user=ANALYST, **body):  # noqa: F811
    r = client.post(f"/api/engagement/companies/{x}/vote-gaps", headers=user, json=body)
    assert r.status_code == status, r.text
    return r.json()


@needs_pg
def test_a_reason_closes_a_gap_and_lands_on_the_engagement(db, client, desk, one, x):  # noqa: F811  # AC-65, AC-71
    item = _gap_setup(db, one, x)
    assert acknowledge(client, x, item_id=item, engagement_id=one.id, reason=" Plan was announced ") == {"item_id": item}
    vote = get(client, x)["votes"][0]
    assert (vote["link"], vote["gap_reason"], vote["reviewed"]["reason"], vote["reviewed"]["on"]) == ("aligned", None, "Plan was announced", datetime.now(UTC).date().isoformat())
    assert [r for r in _links(db, one.id) if r["vote_item_id"] == item][0]["link_type"] == "historical_context"
    happened = one()["events"]
    assert any(h["title"] == "Vote gap reviewed" and "Plan was announced" in (h["text"] or "") for h in happened)


@needs_pg
def test_the_review_lands_on_the_objective_that_links_the_vote(db, client, desk, one, x):  # noqa: F811  # AC-65
    item = _gap_setup(db, one, x)
    _sql(db, "INSERT INTO stw_objectives (source, objective_id, engagement_id, status, objective_type, description) VALUES ('test', 'o-link', :e, 'in_progress', 'strategic', 'Second goal')", e=one.id)
    _sql(db, "INSERT INTO stw_objective_vote_links (objective_id, vote_item_id, link_type, created_at) VALUES ('o-link', :i, 'conditional_warning', now())", i=item)
    acknowledge(client, x, item_id=item, engagement_id=one.id, reason="Plan was announced")
    rows = _sql(db, "SELECT objective_id, link_type FROM stw_objective_vote_links WHERE vote_item_id = :i", i=item)
    assert [(r["objective_id"], r["link_type"]) for r in rows] == [("o-link", "historical_context")]


@needs_pg
def test_a_blank_reason_and_a_vote_that_is_no_gap_are_refused(db, client, desk, one, x):  # noqa: F811  # AC-66, AC-67, AC-68
    item = _gap_setup(db, one, x)
    acknowledge(client, x, 422, item_id=item, engagement_id=one.id, reason="  ")
    assert get(client, x)["votes"][0]["link"] == "gap"
    acknowledge(client, x, 404, item_id="nope", engagement_id=one.id, reason="Why")
    acknowledge(client, x, 404, item_id=item, engagement_id="nope", reason="Why")
    acknowledge(client, x, 422, item_id=item, engagement_id=one.id, reason="Why", next_item_id="nope")
    _sql(db, "UPDATE vote_decisions SET against_management = true")
    assert acknowledge(client, x, 409, item_id=item, engagement_id=one.id, reason="Why")["detail"] == "This vote is not a gap."


@needs_pg
def test_a_viewer_may_not_acknowledge(db, client, desk, one, x):  # noqa: F811  # AC-69
    item = _gap_setup(db, one, x)
    acknowledge(client, x, 403, user=VIEWER, item_id=item, engagement_id=one.id, reason="Why")


@needs_pg
def test_the_coming_item_is_linked_but_its_expected_vote_stays(db, client, desk, one, x):  # noqa: F811  # AC-93
    item = _gap_setup(db, one, x)
    coming = _meeting(db, "M9", x, when=datetime.now(UTC) + timedelta(days=30), proponents=("issuer",))[0]
    one("POST", "/escalate", step="vote_against_management", reason="No plan", meeting_id="M9", against_item_ids=[coming])
    _recommend(db, coming, "M9", "for", "for")
    acknowledge(client, x, item_id=item, engagement_id=one.id, reason="Plan was announced", next_item_id=coming)
    items = {i["item_id"]: i for i in get(client, x)["next_meeting"]["items"]}
    assert (items[coming]["expected"], items[coming]["because"]) == ("against", "escalation")
    assert {r["vote_item_id"]: r["link_type"] for r in _links(db, one.id)}[coming] == "conditional_warning"
