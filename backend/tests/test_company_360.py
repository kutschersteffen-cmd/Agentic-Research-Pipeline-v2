"""Spec company-360, slice 2: the answer behind the Stewardship tab, the next meeting with the vote we expect, our own votes
against the open topics."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from arp.domains.data_hub.public import HeldCompany, HeldOn
from arp.domains.stewardiq.company_360 import _holding
from tests.test_company_360_ladder import _meeting, _sql
from tests.test_desk_engagements import TODAY, call, one  # noqa: F401
from tests.test_engagement_list import desk, x  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401

HEAD = {"Authorization": "Bearer t_monitor1"}
MEETING = datetime(2026, 5, 7, 12, tzinfo=UTC)
ENV, SOCIAL = ["Environment or Climate"], ["OTHER SOCIAL ISSUES"]


def get(client, x, kind="company-360", status=200):  # noqa: F811
    r = client.get(f"/api/stewardship/issuers/{x}/{kind}", headers=HEAD)
    assert r.status_code == status, r.text
    return r.json()


def own_meeting(dsn, company, meeting_id="V1", when=MEETING, items=(("1", "Climate report", ENV, "shareholder", "for", False),)):
    """A meeting of our own votes with an item and one decision each: (number, description, categories, proponent, vote, against)."""
    _sql(dsn, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, issuer_name, meeting_date, meeting_type, isin) "
              "VALUES (:m, 'vds', :c, 'x', :d, 'Annual', 'DE000TEST0001')", m=meeting_id, c=company, d=when)
    for n, description, categories, proponent, vote, against in items:
        item = f"{meeting_id}-{n}"
        _sql(dsn, "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) "
                  "VALUES (:i, 'vds', :m, :n, :d, :c, :p)", i=item, m=meeting_id, n=n, d=description, c=categories, p=proponent)
        _sql(dsn, "INSERT INTO vote_decisions (decision_id, source, item_id, vote, against_management) VALUES (:d, 'vds', :i, :v, :a)",
             d=f"d-{item}", i=item, v=vote, a=against)
    return f"{meeting_id}-1"


def promise(dsn, engagement_id, due, status="open", pid="p1"):
    _sql(dsn, "INSERT INTO stw_commitments (source, commitment_id, engagement_id, text, status, target_date, made_at) "
              "VALUES ('test', :p, :e, 'Plan', :s, :d, now())", p=pid, e=engagement_id, s=status, d=due)


def started(dsn, engagement_id, day="2025-01-01"):
    _sql(dsn, "UPDATE stw_engagements SET started_at = :d WHERE engagement_id = :e", d=day, e=engagement_id)
    _sql(dsn, "UPDATE stw_objectives SET target_date = NULL WHERE engagement_id = :e", e=engagement_id)


@needs_pg
def test_an_unknown_company_and_an_empty_one(db, client, x):  # noqa: F811  # AC-23, AC-24
    get(client, "00000000-0000-0000-0000-000000000000", status=404)
    get(client, "not-a-uuid", status=422)
    assert get(client, x) == {"isin": "DE000TEST0001", "holding": {"financed_t": None, "financed_share_pct": None}, "next_meeting": None, "votes": [], "planned": [], "tracker": {"missing": [], "upcoming": None}}


@needs_pg
def test_the_page_lists_all_commitments(db, client, one, x):  # noqa: F811  # AC-22
    promise(db, one.id, "2026-12-31", "open", "p1")
    promise(db, one.id, "2026-12-31", "Fulfilled", "p2")
    promise(db, one.id, "2026-12-31", "missed", "p3")
    engagement = get(client, x, "stewardship")["engagements"][0]
    assert sorted(c["status"] for c in engagement["commitments"]) == ["missed", "open", "verified"]
    assert [p["commitment_id"] for p in engagement["promises"]] == ["p1"]
    assert (engagement["escalation_stage"], engagement["escalation"], engagement["purpose"]) == ("private_engagement", [], "change")


@needs_pg
def test_the_next_meeting_is_the_first_from_today(db, client, x):  # noqa: F811  # AC-25
    yesterday, today, later = (datetime.now(UTC).replace(hour=12, minute=0) + timedelta(days=d) for d in (-1, 0, 30))
    for n, when in enumerate((yesterday, today, later)):
        _meeting(db, f"M{n}", x, when=when)
    assert get(client, x)["next_meeting"]["date"] == today.date().isoformat()


@needs_pg
def test_the_items_of_the_next_meeting_come_in_the_order_of_their_numbers(db, client, x):  # noqa: F811  # AC-25
    first, second = _meeting(db, "M1", x, when=datetime.now(UTC) + timedelta(days=30))
    _sql(db, "UPDATE vote_items SET item_number = '4.20' WHERE item_id = :i", i=first)
    _sql(db, "UPDATE vote_items SET item_number = '4.5' WHERE item_id = :i", i=second)
    assert [i["item_number"] for i in get(client, x)["next_meeting"]["items"]] == ["4.5", "4.20"]


def _recommend(dsn, item, meeting, policy, final, trace=(), reason=None):
    _sql(dsn, "INSERT INTO vote_recommendations (rec_id, item_id, meeting_id, policy_version, item_kind, policy_direction, final_direction, status, trace, "
              "evaluated_by, override_reason, created_at, updated_at) VALUES (:r, :i, :m, 0, 'other', :p, :f, 'evaluated', CAST(:t AS jsonb), 'x', :o, now(), now())",
         r=f"r-{item}", i=item, m=meeting, p=policy, f=final, t=json.dumps(list(trace)), o=reason)


@needs_pg
def test_the_expected_vote_comes_from_an_escalation_or_the_guidelines(db, client, one, x):  # noqa: F811  # AC-26, AC-27, AC-28, AC-92
    i1, i2, i3, i4 = _meeting(db, "M1", x, proponents=("issuer",) * 4)
    _recommend(db, i1, "M1", "for", "for")
    _recommend(db, i2, "M1", "against", "against", [{"issue_id": "board.tenure", "outcome": "fired", "reason": "Too long"}])
    _recommend(db, i4, "M1", "for", "against", reason="Known case")
    items = {i["item_id"]: i for i in get(client, x)["next_meeting"]["items"]}
    assert [(items[i]["expected"], items[i]["because"]) for i in (i1, i2, i3)] == [("for", "guidelines"), ("against", "guidelines"), (None, None)]
    assert (items[i2]["reason"], items[i2]["rule"]) == ("Too long", "board.tenure")
    assert (items[i4]["expected"], items[i4]["reason"], items[i4]["rule"]) == ("against", "Known case", None)
    one("POST", "/escalate", step="vote_against_management", reason="No plan", meeting_id="M1", against_item_ids=[i1])
    first = {i["item_id"]: i for i in get(client, x)["next_meeting"]["items"]}[i1]
    assert (first["expected"], first["because"], first["reason"], first["rule"], first["recommendation"]) == ("against", "escalation", "No plan", "stewardship.engagement_escalation", "for")
    _sql(db, "UPDATE stw_engagements SET status = 'resolved' WHERE engagement_id = :e", e=one.id)
    again = {i["item_id"]: i for i in get(client, x)["next_meeting"]["items"]}[i1]
    assert (again["expected"], again["because"]) == ("for", "guidelines")


def _gap_setup(db, one, x, *, due="2025-12-31", **meeting):  # noqa: F811
    started(db, one.id)
    if due:
        promise(db, one.id, due)
    return own_meeting(db, x, **meeting)


@needs_pg
def test_a_vote_with_management_against_an_overdue_promise_is_a_gap(db, client, one, x):  # noqa: F811  # AC-29, AC-30, AC-31
    item = _gap_setup(db, one, x)
    vote = get(client, x)["votes"][0]
    assert (vote["item_id"], vote["link"], vote["gap_reason"], vote["engagement_ids"]) == (item, "gap", "Promise overdue since 31 Dec 2025", [one.id])
    _sql(db, "UPDATE vote_decisions SET against_management = true")
    assert get(client, x)["votes"][0]["link"] == "aligned"
    _sql(db, "UPDATE vote_decisions SET against_management = false")
    _sql(db, "UPDATE stw_commitments SET target_date = '2026-06-30'")
    assert get(client, x)["votes"][0]["link"] == "aligned"


@needs_pg
def test_the_reason_of_a_gap_follows_the_order_of_the_decision(db, client, one, x):  # noqa: F811  # AC-32, AC-33
    _gap_setup(db, one, x)
    one("POST", "/escalate", step="vote_against_management", reason="R")
    _sql(db, "UPDATE stw_engagements SET extension_metadata = jsonb_set(extension_metadata, '{escalation,0,at}', '\"2026-04-01T00:00:00+00:00\"')")
    assert get(client, x)["votes"][0]["gap_reason"] == "Escalated to Vote Against Management on 1 Apr 2026"
    _sql(db, "DELETE FROM stw_commitments")
    _sql(db, "UPDATE stw_engagements SET extension_metadata = extension_metadata - 'escalation'")
    _sql(db, "UPDATE stw_objectives SET target_date = '2026-03-31' WHERE engagement_id = :e", e=one.id)
    assert get(client, x)["votes"][0]["gap_reason"] == "Target date missed on 31 Mar 2026"


@needs_pg
def test_what_is_not_linked_or_too_old_is_no_gap(db, client, one, x):  # noqa: F811  # AC-34, AC-35, AC-36, AC-37
    _gap_setup(db, one, x)
    _sql(db, "UPDATE stw_engagements SET started_at = '2026-08-01' WHERE engagement_id = :e", e=one.id)
    assert get(client, x)["votes"][0]["link"] == "standalone"
    _sql(db, "UPDATE stw_engagements SET started_at = '2025-01-01' WHERE engagement_id = :e", e=one.id)
    _sql(db, "UPDATE vote_items SET description = 'Elect Jane Roe', categories = '{}', proponent = 'issuer'")
    assert get(client, x)["votes"][0]["link"] == "standalone"
    _sql(db, "UPDATE vote_meetings SET source = 'sec'")
    assert get(client, x)["votes"] == []


@needs_pg
def test_an_old_meeting_is_never_a_gap(db, client, one, x):  # noqa: F811  # AC-36
    _gap_setup(db, one, x, when=datetime(2023, 5, 7, 12, tzinfo=UTC), due="2022-12-31")
    _sql(db, "UPDATE stw_engagements SET started_at = '2022-01-01' WHERE engagement_id = :e", e=one.id)
    assert get(client, x)["votes"][0]["link"] == "aligned"


@needs_pg
def test_other_social_issues_count_as_social_for_an_ai_topic(db, client, x, call):  # noqa: F811  # AC-91
    made = call("POST", status=201, company_uuid=x, purpose="change", goal="G", theme_id="ai", until="2027-06-30", lead="L")
    started(db, made["engagement_id"])
    own_meeting(db, x, items=(("1", "Report", SOCIAL, "shareholder", "for", False),))
    vote = get(client, x)["votes"][0]
    assert (vote["engagement_ids"], vote["link"]) == ([made["engagement_id"]], "aligned")


@needs_pg
def test_a_link_to_the_filed_twin_and_a_director_election_with_a_link(db, client, one, x):  # noqa: F811  # AC-90, AC-96
    started(db, one.id)
    own_meeting(db, x, items=(("1a", "Elect Jane Roe", [], "issuer", "for", False),))
    one("POST", "/escalate", step="vote_against_management", reason="R")
    _sql(db, "UPDATE stw_engagements SET extension_metadata = jsonb_set(extension_metadata, '{escalation,0,at}', '\"2026-04-01T00:00:00+00:00\"')")
    _sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, issuer_name, meeting_date, isin) VALUES ('F1', 'sec', :c, 'x', :d, 'DE000TEST0001')", c=x, d=MEETING)
    _sql(db, "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES ('F1-1a', 'sec', 'F1', ' 1A ', 'Elect Jane Roe', '{}', 'issuer')")
    goal = _sql(db, "SELECT objective_id FROM stw_objectives WHERE engagement_id = :e", e=one.id)[0]["objective_id"]
    _sql(db, "INSERT INTO stw_objective_vote_links VALUES (:o, 'F1-1a', 'conditional_warning', 'n', now())", o=goal)
    vote = get(client, x)["votes"][0]
    assert (vote["link"], vote["gap_engagement_ids"], vote["gap_reason"]) == ("gap", [one.id], "Escalated to Vote Against Management on 1 Apr 2026")


@needs_pg
def test_planned_engagements_come_from_today_on(db, client, one, x):  # noqa: F811  # AC-89
    soon = (TODAY + timedelta(days=3)).isoformat()
    _sql(db, "UPDATE stw_engagements SET planned_meeting_date = :d WHERE engagement_id = :e", d=soon, e=one.id)
    assert get(client, x)["planned"] == [{"engagement_id": one.id, "date": soon, "text": "Publish a target for 2030", "with_whom": None}]


def test_financed_share_is_one_decimal_and_null_without_a_value():  # AC-87, AC-88
    held = HeldOn(companies={"a": HeldCompany(financed_t=1_200_000), "b": HeldCompany(financed_t=3_800_000), "c": HeldCompany()})
    assert _holding(held, "a") == {"financed_t": 1_200_000, "financed_share_pct": 24.0}
    assert _holding(held, "c") == {"financed_t": None, "financed_share_pct": None}
