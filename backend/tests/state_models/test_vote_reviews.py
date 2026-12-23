"""Ratings of the proxy team (spec proxy-desk VR1-VR3), on Postgres: rating an item, withdrawing the rating and using a
correction once, in any order. VR1: no step changes a stored recommendation. VR2: a correction leaves `new` only by being
used, and is never used twice. VR3: no rating is lost."""

from __future__ import annotations

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.db.session import transaction
from arp.domains.stewardiq import vote_reviews
from arp.domains.stewardiq.vote_store import NotFound
from arp.domains.stewardiq.vote_workflow import VoteRefused

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/stewardiq/vote_reviews.py",)
SYNC = "253cbb98"
ITEMS = ("I1", "I2")
RECOMMENDATIONS = "SELECT row_to_json(r)::text FROM vote_recommendations r ORDER BY item_id"
SEED = (
    "DELETE FROM app_documents WHERE namespace = 'vote_reviews'; DELETE FROM vote_recommendations; DELETE FROM vote_items; DELETE FROM vote_meetings; "
    "INSERT INTO vote_meetings (meeting_id, source) VALUES ('M', 't'); "
    "INSERT INTO vote_items (item_id, source, meeting_id) VALUES ('I1', 't', 'M'), ('I2', 't', 'M'); "
    "INSERT INTO vote_recommendations (rec_id, item_id, meeting_id, policy_version, item_kind, policy_direction, final_direction, "
    "status, trace, evaluated_by, created_at, updated_at) "
    "VALUES ('R1', 'I1', 'M', 0, 'other', 'for', 'for', 'proposed', '[]', 'a', now(), now()), "
    "('R2', 'I2', 'M', 0, 'other', 'against', 'against', 'proposed', '[]', 'a', now(), now())"
)


class Refused(Exception):
    """The search for missing facts did not start."""


class ReviewMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.dsn, self.engine = dsn, create_engine(dsn)
        with self.engine.begin() as conn:
            conn.execute(text(SEED))
            self.stored = conn.scalars(text(RECOMMENDATIONS)).all()
        self.given: dict[str, list[str]] = {i: [] for i in ITEMS}  # the reasons of every rating an item was given
        self.usable: dict[str, bool] = dict.fromkeys(ITEMS, False)  # the current rating is a correction not used yet

    def teardown(self):
        self.engine.dispose()

    @rule(item=st.sampled_from(ITEMS), direction=st.sampled_from(("for", "against")), cause=st.sampled_from((None, "judgement")))
    def rate(self, item, direction, cause):
        reason = f"reason number {len(self.given[item])}"
        given = {"direction": direction, "cause": cause, "reason": reason, "fact_id": None, "fact_key": None, "rule_id": None}
        try:
            with transaction(self.dsn) as s:
                rating = vote_reviews.new_rating(s, item, given, "alice")
        except VoteRefused:
            assert cause is None
            return
        vote_reviews.keep(self.dsn, rating)
        self.given[item].append(reason)
        self.usable[item] = cause is not None

    @rule(item=st.sampled_from(ITEMS))
    def withdraw(self, item):
        rated = (vote_reviews.ratings(self.dsn).get(item) or {}).get("current") is not None
        if not rated:
            with pytest.raises(NotFound):
                vote_reviews.withdraw(self.dsn, item)
            return
        vote_reviews.withdraw(self.dsn, item)
        self.usable[item] = False

    @rule(item=st.sampled_from(ITEMS), starts=st.booleans())
    def use(self, item, starts):
        used = []

        def action():
            if not starts:
                raise Refused
            used.append(item)

        try:
            vote_reviews.use(self.dsn, item, "sent_to_argus", action)
        except (NotFound, VoteRefused):
            assert not self.usable[item], "VR2: a correction that was not used is refused"
        except Refused:
            assert self.usable[item], "VR2: a used correction was used again"
        else:
            assert self.usable[item], "VR2: a used correction was used again"
            self.usable[item] = False
        assert not used or not self.usable[item]

    @invariant()
    def rules_hold(self):
        with self.engine.connect() as conn:
            assert conn.scalars(text(RECOMMENDATIONS)).all() == self.stored, "VR1: a recommendation changed"
        for item in ITEMS:
            doc = vote_reviews.ratings(self.dsn).get(item) or {"current": None, "history": []}
            kept = [*doc["history"], *([doc["current"]] if doc["current"] else [])]
            assert [r["reason"] for r in kept] == self.given[item], "VR3: a rating was lost"
            assert ((doc["current"] or {}).get("status") == "new") == self.usable[item], "VR2: wrong status"


def test_vote_reviews(pg):
    run_state_machine_as_test(lambda: ReviewMachine(pg), settings=settings.get_profile("state-models"))
