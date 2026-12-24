"""Spec company-360, slice 5: a past vote with the board that the engagement page asks about is a gap here too (AC-100 to AC-115)."""

from __future__ import annotations

import pytest

from tests.test_company_360 import get, promise
from tests.test_company_360_gaps import acknowledge
from tests.test_company_360_ladder import _sql
from tests.test_desk_engagements import TODAY, call  # noqa: F401
from tests.test_desk_today import api  # noqa: F401
from tests.test_engagement_list import desk, x  # noqa: F401
from tests.test_goal_votes import BOARD, PAY, _at, _meeting
from tests.test_goal_votes import start as _started  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401

WITH_THE_BOARD = "Voted with the board while the goal is open"
REASON = "Plan was improved"


@pytest.fixture
def start(_started, db):  # noqa: F811
    """As in the tests of the goal's votes, with the engagement itself 90 days old (a goal is never older than its engagement)."""

    def run(company: str, **more) -> str:
        one = _started(company, **more)
        _sql(db, "UPDATE stw_engagements SET started_at = :d WHERE engagement_id = :e", d=_at(-max(90, more.get("days", 60) + 30)), e=_id(one))
        return one

    return run


def _id(one: str) -> str:
    return one.rpartition("/")[2]


def _vote(client, x, index=0):  # noqa: F811
    return get(client, x)["votes"][index]


@needs_pg
def test_a_vote_with_the_board_on_the_goal_while_it_is_open_is_a_gap(db, client, api, start, x):  # noqa: F811  # AC-100, AC-110
    one = start(x)
    _meeting(db, x, -30, (PAY, "for", "for"))
    vote = _vote(client, x)
    assert (vote["link"], vote["gap_reason"], vote["gap_engagement_ids"], vote["engagement_ids"]) == ("gap", WITH_THE_BOARD, [_id(one)], [_id(one)])
    young = start(x, theme="transition", goal="Link pay to emissions", days=10)  # its goal is newer than the vote
    assert _vote(client, x)["gap_engagement_ids"] == [_id(one)] and young != one


@needs_pg
def test_a_goal_younger_than_the_vote_makes_no_gap(db, client, api, start, x):  # noqa: F811  # AC-110
    start(x, days=10)
    _meeting(db, x, -30, (PAY, "for", "for"))
    assert _vote(client, x)["link"] != "gap"


@needs_pg
def test_acknowledging_writes_the_reason_as_the_note_of_the_line(db, client, api, start, x):  # noqa: F811  # AC-101
    one = start(x)
    item = f"{_meeting(db, x, -30, (PAY, 'for', 'for'))}-1"
    acknowledge(client, x, item_id=item, engagement_id=_id(one), reason=REASON)
    [line] = api("GET", f"{one}/votes")["lines"]
    assert (line["state"], line["note"]["text"]) == ("explained", REASON)
    assert not _sql(db, "SELECT 1 FROM stw_objective_vote_links WHERE vote_item_id = :i", i=item)
    vote = _vote(client, x)
    assert (vote["link"], vote["reviewed"]["reason"]) == ("aligned", REASON)


@needs_pg
def test_a_note_and_taking_it_back_follow_on_both_pages(db, client, api, start, x):  # noqa: F811  # AC-102, AC-103, AC-104
    one = start(x)
    note = f"{one}/votes/{_meeting(db, x, -30, (PAY, 'for', 'for'))}/note"
    api("PUT", note, json={"answer": "reason", "text": REASON})
    vote = _vote(client, x)
    assert (vote["link"], vote["reviewed"]["reason"], vote["reviewed"]["on"]) == ("aligned", REASON, TODAY.isoformat())
    api("DELETE", note)
    vote = _vote(client, x)
    assert (vote["link"], vote["reviewed"]) == ("gap", None)
    api("PUT", note, json={"answer": "other_topic"})
    vote = _vote(client, x)
    assert (vote["link"], vote["reviewed"]["reason"]) == ("aligned", "Not about this goal")


@needs_pg
def test_one_gap_a_line_the_first_item_by_number(db, client, api, start, x):  # noqa: F811  # AC-105, AC-106
    start(x)
    meeting = _meeting(db, x, -30, (PAY, "for", "for"), (PAY, "for", "for"))
    assert [v["link"] for v in get(client, x)["votes"]] == ["gap", "aligned"]
    assert get(client, x)["votes"][0]["item_number"] == "1"
    _sql(db, "UPDATE vote_decisions SET vote = 'against' WHERE item_id = :i", i=f"{meeting}-2")
    assert "gap" not in {v["link"] for v in get(client, x)["votes"]}


@needs_pg
def test_a_gap_by_a_promise_keeps_its_own_reason(db, client, api, start, x):  # noqa: F811  # AC-107
    one = start(x)
    promise(db, _id(one), str(TODAY.replace(year=TODAY.year - 1)), pid="p1")
    _meeting(db, x, -30, (PAY, "for", "for"))
    [vote] = [v for v in get(client, x)["votes"] if v["link"] == "gap"]
    assert vote["gap_reason"].startswith("Promise overdue since")


@needs_pg
def test_the_pane_counts_these_gaps(db, client, api, start, x):  # noqa: F811  # AC-108
    start(x)
    _meeting(db, x, -30, (PAY, "for", "for"), (PAY, "for", "for"))
    r = client.get("/api/stewardship/issuer-needs", headers={"Authorization": "Bearer t_monitor1"})
    assert [i["gaps"] for i in r.json()["issuers"] if i["company_uuid"] == x] == [1]


@needs_pg
def test_a_note_counts_for_its_engagement_only(db, client, api, start, x):  # noqa: F811  # AC-109
    one = start(x)
    other = start(x, theme="transition", goal="Link pay to emissions")
    note = f"{one}/votes/{_meeting(db, x, -30, (PAY, 'for', 'for'))}/note"
    api("PUT", note, json={"answer": "reason", "text": REASON})
    vote = _vote(client, x)
    assert (vote["link"], vote["gap_engagement_ids"], vote["reviewed"]) == ("gap", [_id(other)], None)


@needs_pg
def test_a_gap_is_not_acknowledged_for_an_item_of_another_meeting(db, client, api, start, x):  # noqa: F811  # AC-111
    one = start(x)
    item = f"{_meeting(db, x, -30, (PAY, 'for', 'for'))}-1"
    acknowledge(client, x, 422, item_id=item, engagement_id=_id(one), reason=REASON, next_item_id="nope")
    assert [line["state"] for line in api("GET", f"{one}/votes")["lines"]] == ["to_check"]


@needs_pg
def test_a_note_on_a_director_election_links_it_to_the_engagement(db, client, api, start, x):  # noqa: F811  # AC-113
    one = start(x, goal="Independent chair of the board")
    note = f"{one}/votes/{_meeting(db, x, -30, (BOARD, 'for', 'for'))}/note"
    api("PUT", note, json={"answer": "reason", "text": REASON})
    vote = _vote(client, x)
    assert (vote["link"], vote["engagement_ids"]) == ("aligned", [_id(one)])


@needs_pg
def test_an_older_review_of_the_vote_adds_no_gap(db, client, api, start, x):  # noqa: F811  # AC-114
    one = start(x)
    item = f"{_meeting(db, x, -30, (PAY, 'for', 'for'))}-1"
    objective = _sql(db, "SELECT objective_id FROM stw_objectives WHERE engagement_id = :e", e=_id(one))[0]["objective_id"]
    _sql(db, "INSERT INTO stw_objective_vote_links (objective_id, vote_item_id, link_type, link_note, created_at) "
             "VALUES (:o, :i, 'historical_context', 'Known', now())", o=objective, i=item)
    assert "gap" not in {v["link"] for v in get(client, x)["votes"]}


@needs_pg
def test_a_note_still_counts_when_the_meeting_has_no_line_any_more(db, client, api, start, x):  # noqa: F811  # AC-115
    one = start(x, days=500)
    promise(db, _id(one), _at(-450)[:10], pid="p1")
    meeting = _meeting(db, x, -30, (PAY, "for", "for"))
    acknowledge(client, x, item_id=f"{meeting}-1", engagement_id=_id(one), reason=REASON)
    _sql(db, "UPDATE vote_meetings SET meeting_date = :d WHERE meeting_id = :m", d=_at(-400), m=meeting)  # 400 days later, as seen from the vote
    assert api("GET", f"{one}/votes")["lines"] == []
    vote = _vote(client, x)
    assert (vote["link"], vote["reviewed"]["reason"]) == ("aligned", REASON)
