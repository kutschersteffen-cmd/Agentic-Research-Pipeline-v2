"""Spec engagement-votes-targets, slice 1: our votes on the topic of an engagement's goal."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from arp.domains.stewardiq.desk.goal_votes import topics_of
from tests.test_desk_engagements import TODAY, UNTIL, call  # noqa: F401
from tests.test_desk_standards import APPROVER
from tests.test_desk_today import api  # noqa: F401
from tests.test_engagement_list import VIEWER, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401

PAY, BOARD, CLIMATE, SOCIAL = "SECTION 14A SAY-ON-PAY VOTES", "DIRECTOR ELECTIONS", "ENVIRONMENT OR CLIMATE", "OTHER SOCIAL ISSUES"
REASON = "The goal is open yet."


@pytest.fixture
def start(api, db):  # noqa: F811
    """A started engagement whose goal is 60 days old; gives its address."""

    def run(company: str, goal: str = "Link 20 % of pay to targets", theme: str = "corporate_governance", days: int = 60) -> str:
        body = {"company_uuid": company, "purpose": "change", "goal": goal, "theme_id": theme, "until": UNTIL, "lead": "S. Lead"}
        engagement_id = api("POST", "/engagements", 201, json=body)["engagement_id"]
        _sql(db, "UPDATE stw_objectives SET started_at = :d WHERE engagement_id = :e", d=_at(-days), e=engagement_id)
        return f"/engagements/{engagement_id}"

    return run


def _at(days: int) -> str:
    return f"{TODAY + timedelta(days=days)}T10:00:00Z"


def _meeting(db, company: str, days: int, *items: tuple, source: str = "vds", ahead: bool = False) -> str:  # noqa: F811
    """`items` are (category, our vote or recommended direction, what the board says); the text follows from the category."""
    meeting = f"m{days}{company[:4]}"
    _sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, meeting_date) VALUES (:m, :s, :c, :d)", m=meeting, s=source, c=company, d=_at(days))
    for n, (category, vote, board) in enumerate(items, start=1):
        item = f"{meeting}-{n}"
        _sql(db, """INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent, management_recommendation)
                    VALUES (:i, :s, :m, :n, :t, ARRAY[:c], :p, :b)""", i=item, s=source, m=meeting, n=str(n), c=category, b=board,
             t="Elect Director J. Doe" if category == BOARD else f"Item {n}", p="shareholder" if category in (CLIMATE, SOCIAL) else "issuer")
        if ahead and vote:
            _sql(db, """INSERT INTO vote_recommendations (rec_id, item_id, meeting_id, policy_version, item_kind, policy_direction, final_direction, status, trace,
                                                          evaluated_by, created_at, updated_at)
                        VALUES (:r, :i, :m, 1, 'x', :v, :v, :st, '[]', 'rules', now(), now())""",
                 r=f"r-{item}", i=item, m=meeting, v=vote, st="refer" if vote == "refer" else "evaluated")
        elif vote:
            _sql(db, "INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES (:d, :s, :i, :v)", d=f"d-{item}", s=source, i=item, v=vote)
    return meeting


def _states(api, one: str) -> list[str]:  # noqa: F811
    return [v["state"] for v in api("GET", f"{one}/votes")["lines"]]


@pytest.mark.parametrize("theme, goal, topics", [
    ("transition", "Link pay to emissions", ["pay", "climate"]), ("corporate_governance", "Publish the attendance of every board member", ["board"]),
    ("corporate_governance", "Change the Auditor", ["audit"]), ("ai", "Name a board committee", []), ("corporate_governance", "Improve payment terms", []),
    ("financial_matters", "Tax report", ["capital"])])
def test_the_theme_and_the_words_of_the_goal_give_its_topics(theme, goal, topics):  # AC-5, AC-7, AC-42
    assert topics_of(theme, goal) == topics


@needs_pg
def test_a_vote_with_the_board_on_the_topic_of_an_open_goal_is_to_check(db, api, start, x):  # noqa: F811  # AC-1, AC-3
    one = start(x)
    _meeting(db, x, -30, (PAY, "for", "for"), (BOARD, "against", "for"))
    votes = api("GET", f"{one}/votes")
    [line] = votes["lines"]
    assert votes["topics"] == ["pay"] and (line["state"], line["ahead"], line["note"]) == ("to_check", False, None)
    assert [(i["number"], i["vote"], i["board"], i["status"]) for i in line["items"]] == [("1", "for", "for", None)]
    assert api("GET", "/votes-to-check") == {"engagement_ids": [one.rpartition("/")[2]]}


@needs_pg
@pytest.mark.parametrize("days, items, states", [
    (-30, [(PAY, "against", "for")], ["fits"]), (-30, [(PAY, "abstain", "for")], ["fits"]), (-30, [(PAY, "do_not_vote", "for")], []),  # AC-2, AC-40
    (-90, [(PAY, "for", "for")], ["before_goal"]), (-90, [(PAY, "against", "for")], ["before_goal"]),  # AC-4, AC-41
    (-365, [(PAY, "for", "for")], ["before_goal"]), (-366, [(PAY, "for", "for")], []), (-1, [(PAY, "for", None)], ["to_check"]),  # AC-9
    (-1, [(PAY, "abstain", None)], ["to_check"]), (-1, [(PAY, "against", None)], ["fits"])])  # AC-49
def test_past_meetings(db, api, start, x, days, items, states):  # noqa: F811
    one = start(x)
    _meeting(db, x, days, *items)
    assert _states(api, one) == states and api("GET", "/votes-to-check")["engagement_ids"] == ([one.rpartition("/")[2]] if states == ["to_check"] else [])


@needs_pg
def test_other_topics_other_companies_and_filed_votes(db, api, start, x, y):  # noqa: F811  # AC-5, AC-6, AC-8, AC-43
    board = start(x, "Publish the attendance of every board member")
    climate = start(x, "Set a target", "transition")
    people = start(y, "Extend audits", "supply_chain_human_rights")
    _meeting(db, x, -20, (BOARD, "for", "for"), (BOARD, "against", "for"), (BOARD, "for", "for"), (CLIMATE, "for", "against"))
    _meeting(db, x, -10, (BOARD, "for", "for"), source="npx_urth_demo")
    _meeting(db, y, -20, (SOCIAL, "against", "against"))
    [line] = api("GET", f"{board}/votes")["lines"]
    assert (len(line["items"]), line["state"]) == (3, "fits")
    assert (_states(api, climate), _states(api, people)) == (["fits"], ["to_check"])


@needs_pg
def test_only_the_next_meeting_counts_with_what_is_recommended(db, api, start, x):  # noqa: F811  # AC-10, AC-11, AC-39, AC-45
    one = start(x)
    _meeting(db, x, 200, (PAY, "against", "for"), ahead=True)
    _meeting(db, x, 20, (PAY, "for", "for"), (PAY, "refer", "for"), ahead=True)
    [line] = api("GET", f"{one}/votes")["lines"]
    assert (line["ahead"], line["day"], line["state"]) == (True, (TODAY + timedelta(days=20)).isoformat(), "to_check")
    assert [(i["vote"], i["status"]) for i in line["items"]] == [("for", "evaluated"), (None, "refer")]
    nearer = _meeting(db, x, 0, (PAY, "refer", "for"), (PAY, None, "for"), ahead=True)
    [line] = api("GET", f"{one}/votes")["lines"]
    assert (line["meeting_id"], line["ahead"], line["state"]) == (nearer, True, "not_recommended")
    api("POST", f"{one}/votes/{nearer}/against-board", 409, json={"item_ids": [f"{nearer}-2"], "reason": REASON})


@needs_pg
def test_a_vote_against_the_board_is_requested_and_can_be_rejected(db, api, start, x, y):  # noqa: F811  # AC-12, AC-13, AC-14, AC-38
    one = start(x)
    meeting, other = _meeting(db, x, 20, (PAY, "for", "for"), (BOARD, "for", "for"), ahead=True), _meeting(db, y, 20, (PAY, "for", "for"), ahead=True)
    url, first = f"{one}/votes/{meeting}/against-board", f"{meeting}-1"
    api("POST", url, 422, json={"item_ids": [first], "reason": REASON[:19]})
    api("POST", url, 422, json={"item_ids": [], "reason": REASON})
    api("POST", url, 404, json={"item_ids": [first, f"{meeting}-2"], "reason": REASON})
    api("POST", f"{one}/votes/{other}/against-board", 404, json={"item_ids": [f"{other}-1"], "reason": REASON})
    _sql(db, "UPDATE vote_recommendations SET status = 'approved' WHERE item_id = :i", i=first)
    api("POST", url, 409, json={"item_ids": [first], "reason": REASON})
    _sql(db, "UPDATE vote_recommendations SET status = 'evaluated' WHERE item_id = :i", i=first)
    _freeze(db, meeting)
    api("POST", url, 409, json={"item_ids": [first], "reason": REASON})
    _sql(db, "DELETE FROM vote_meeting_freezes")
    assert _states(api, one) == ["to_check"]
    [line] = api("POST", url, json={"item_ids": [first], "reason": REASON})["lines"]
    assert (line["state"], line["items"][0]["vote"], line["items"][0]["status"]) == ("fits", "against", "override_requested")
    assert api("GET", one)["events"][0]["title"] == "Vote against the board requested"
    api("POST", f"/api/stewardship/voting/recommendations/r-{first}/reject-override", user=APPROVER)
    assert _states(api, one) == ["to_check"]


def _freeze(db, meeting: str) -> None:  # noqa: F811
    _sql(db, "INSERT INTO vote_meeting_freezes (meeting_id, version, policy_version, snapshot, sha256, frozen_by, frozen_at) VALUES (:m, 1, 1, :s, '', 'a', now())",
         m=meeting, s=json.dumps({}))


@needs_pg
def test_against_a_board_that_is_against_is_for(db, api, start, x):  # noqa: F811  # AC-15
    one = start(x, "Set a target", "transition")
    meeting = _meeting(db, x, 20, (CLIMATE, "against", "against"), ahead=True)
    [line] = api("POST", f"{one}/votes/{meeting}/against-board", json={"item_ids": [f"{meeting}-1"], "reason": REASON})["lines"]
    assert (line["state"], line["items"][0]["vote"]) == ("fits", "for")


@needs_pg
def test_a_person_gives_a_reason_and_takes_it_back(db, api, start, x):  # noqa: F811  # AC-16, AC-17, AC-18, AC-19, AC-21
    one = start(x)
    note = f"{one}/votes/{_meeting(db, x, -30, (PAY, 'for', 'for'))}/note"
    api("PUT", note, 422, json={"answer": "reason", "text": " "})
    api("PUT", f"{one}/votes/none/note", 404, json={"answer": "other_topic"})
    api("PUT", note, 403, VIEWER, json={"answer": "other_topic"})
    api("DELETE", note, 404)
    [line] = api("PUT", note, json={"answer": "reason", "text": "They promised it."})["lines"]
    assert (line["state"], line["note"]["text"]) == ("explained", "They promised it.") and line["note"]["by"] and line["note"]["at"]
    assert api("GET", "/votes-to-check")["engagement_ids"] == []
    [line] = api("DELETE", note)["lines"]
    assert (line["state"], line["note"]) == ("to_check", None)
    assert [e["title"] for e in api("GET", one)["events"][:2]] == ["Note on a vote taken back", "Reason for a vote with the board"]
    assert api("PUT", note, json={"answer": "other_topic"})["lines"][0]["state"] == "other_topic"


@needs_pg
def test_a_vote_that_fits_the_goal_takes_no_reason(db, api, start, x):  # noqa: F811  # AC-50
    one = start(x)
    api("PUT", f"{one}/votes/{_meeting(db, x, -30, (PAY, 'against', 'for'))}/note", 409, json={"answer": "other_topic"})
    assert api("GET", f"{one}/votes")["lines"][0]["note"] is None


@needs_pg
def test_a_closed_engagement_and_a_talk_ask_nothing(db, api, start, x, y):  # noqa: F811  # AC-20, AC-44, AC-48
    one = start(x)
    note = f"{one}/votes/{_meeting(db, x, -30, (PAY, 'for', 'for'))}/note"
    kept = f"{one}/votes/{_meeting(db, x, -20, (PAY, 'for', 'for'))}/note"
    api("PUT", kept, json={"answer": "other_topic"})
    api("POST", f"{one}/close", json={"result": "not_reached", "what_changed": "Done", "our_part": "not_known"})
    assert _states(api, one) == ["other_topic", "with_board"]
    api("PUT", note, 409, json={"answer": "other_topic"})
    api("DELETE", kept, 409)
    api("POST", f"{one}/reopen", json={"reason": "Too early"})
    assert api("DELETE", kept)["lines"][0]["state"] == "to_check"
    talk = api("POST", "/engagements", 201, json={"company_uuid": y, "purpose": "information", "question": "Pay?", "theme_id": "transition", "lead": "S"})
    assert api("GET", f"/engagements/{talk['engagement_id']}/votes") == {"topics": [], "lines": []}
    api("GET", "/engagements/none/votes", 404)
