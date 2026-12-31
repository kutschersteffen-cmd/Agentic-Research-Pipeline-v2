"""Spec ten-small-ux-findings, slice 2: a meeting that is over asks for no decision (AC-14 to AC-19, AC-28, AC-73)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from arp.domains.stewardiq.vote_store import meeting_held
from tests.test_stewardship_voting_api import BASE, DSN, _as, db, evaluated, head_db, meeting_on  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
TODAY = datetime.now(UTC).strftime("%Y-%m-%d")


def waiting() -> dict:
    return _as("analyst1").get("/api/waiting").json()


def test_a_meeting_that_is_over_waits_for_nobody(db, evaluated):  # AC-14, AC-15, AC-17  # noqa: F811
    assert waiting()["ballots"] == 0  # the fixture's meeting is dated 2025-05-14
    queue = _as("analyst1").get("/api/stewardship/review-queue").json()
    assert (queue["ballots"], queue["to_decide"]) == (0, 0)
    meeting_on(db, "2099-05-14")
    assert waiting()["ballots"] == 7
    queue = _as("analyst1").get("/api/stewardship/review-queue").json()
    assert (queue["ballots"], queue["to_decide"]) == (7, 4)


def test_the_day_itself_and_a_missing_date_are_not_over(db, evaluated):  # AC-16  # noqa: F811
    meeting_on(db, TODAY)
    assert waiting()["ballots"] == 7
    meeting_on(db, (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d"))
    assert waiting()["ballots"] == 0
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET meeting_date = NULL WHERE meeting_id = 'M1'"))
    assert waiting()["ballots"] == 7


def test_a_requested_override_still_waits_after_the_meeting(db, evaluated):  # AC-19  # noqa: F811
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_recommendations SET status = 'override_requested' WHERE item_id = 'M1-1'"))
    assert waiting()["ballots"] == 1


def test_the_meeting_says_whether_it_is_over(db, evaluated):  # AC-28, AC-73  # noqa: F811
    def held() -> tuple[bool, bool]:
        detail = _as("analyst1").get(f"{BASE}/meetings/M1").json()
        listed = _as("analyst1").get(f"{BASE}/researched-meetings").json()["meetings"]
        return detail["held"], [m["held"] for m in listed if m["meeting_id"] == "M1"][0]

    assert held() == (True, True)
    meeting_on(db, "2099-05-14")
    assert held() == (False, False)


def test_meeting_held_by_the_utc_day():
    today = datetime(2026, 5, 14, tzinfo=UTC).date()
    assert not meeting_held(None, today)
    assert not meeting_held(datetime(2026, 5, 14, 23, 59, tzinfo=UTC), today)
    assert meeting_held(datetime(2026, 5, 13, 23, 59, tzinfo=UTC), today)
