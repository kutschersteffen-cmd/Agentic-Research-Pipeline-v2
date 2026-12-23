"""Taking back a review decision puts the company's facts back (spec home-inbox-tasks, AC-15b..15g)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from arp.config import Settings
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.company_view import trail
from arp.db.session import transaction
from arp.job_runtime.review_queue import append_decision, effective_decisions
from arp.review.decide import DecisionError, reopen
from arp.review.items import get_item
from arp.schemas.review import ReviewDecision
from tests.db import test_computed_facts as computed
from tests.db.test_conflicts import KEY, _facts, _items, _run

BOB = Principal(user_id="u_bob", name="Bob", role="approver")
P, A, E, AUTO = m.FactStatus.PENDING_REVIEW, m.FactStatus.APPROVED, m.FactStatus.EDITED, m.FactStatus.AUTO_ACCEPTED


@pytest.fixture
def settings(tmp_path):
    return Settings(review_quality_dir=tmp_path / "quality")


def _decide(run_store, decision, *, run_id="r1", key=KEY, **kw):
    append_decision(run_store, run_id, ReviewDecision(
        item_key=key, decision=decision, reason_code="confirmed" if decision == "approve" else "other", reviewer="Bob", user_id="u_bob",
        role="approver", snapshot_id="s", step="first", **kw))


def _current(pg):
    return [(value, status) for value, status, current in _facts(pg) if current]


def test_a_value_waits_again_after_a_reopen_and_a_rejection_then_removes_it(run_store, pg, settings):  # AC-15d
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "approve")
    assert _current(pg) == [(12.0, A)]
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    assert _current(pg) == [(12.0, P)]
    _decide(run_store, "reject")
    assert _current(pg) == []


def test_a_corrected_value_leaves_the_facts_with_the_reopen(run_store, pg, settings):  # AC-15e
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "correct", corrected_value={"value": 13.0})
    assert _current(pg) == [(13.0, E)]
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    assert _current(pg) == [(12.0, P)]
    _decide(run_store, "reject")
    assert _current(pg) == []


@pytest.mark.parametrize("first, second", [(12.0, 13.0), (13.0, 14.0)])
def test_two_reopens_in_a_row_lead_back_to_the_open_value(run_store, pg, settings, first, second):
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    if first == 12.0:
        _decide(run_store, "approve")
    else:
        _decide(run_store, "correct", corrected_value={"value": first})
    before = _current(pg)
    _decide(run_store, "correct", corrected_value={"value": second})
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    assert _current(pg) == before
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    assert _current(pg) == [(12.0, P)]
    _decide(run_store, "approve")
    assert _current(pg) == [(12.0, A)]


def test_two_items_opened_in_the_order_they_were_decided(run_store, pg, settings):
    """The first reopen leaves the second value; the second one goes past the approval that no longer stands."""
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "approve")
    _run(run_store, pg, 13.0, run_id="r2")
    _decide(run_store, "approve", run_id="r2")
    assert _current(pg) == [(13.0, A)]
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    assert _current(pg) == [(13.0, A)]
    reopen(run_store, "r2", KEY, BOB, settings=settings)
    assert _current(pg) == [(12.0, P)]


def test_a_computed_value_comes_back_past_its_own_approval(run_store, pg, settings):
    cid = computed._write(run_store, pg)
    a, c = (f"LEI:X:{f}:{computed.D}" for f in ("a", "c"))
    before = computed._current(pg, cid, "c")
    _decide(run_store, "approve", key=c)
    _decide(run_store, "reject", key=a)
    reopen(run_store, "r1", c, BOB, settings=settings)
    assert computed._current(pg, cid, "c") == []
    reopen(run_store, "r1", a, BOB, settings=settings)
    assert computed._current(pg, cid, "c") == before != []


def test_the_history_leaves_out_a_decision_that_was_taken_back(run_store, pg, settings):
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "correct", corrected_value={"value": 13.0})
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    _decide(run_store, "approve")
    with transaction(pg) as s:
        fact = s.scalar(select(m.CompanyFact.id).where(m.CompanyFact.valid_to.is_(None)))
        assert {d.decision for v in trail(s, fact).versions for d in v.decisions} == {"approve"}


def test_reopening_a_later_rejection_brings_the_approval_back(run_store, pg, settings):  # AC-15b
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "approve")
    _decide(run_store, "reject")
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    item = get_item(run_store, "r1", KEY, BOB)
    assert (item.state, item.decision["decision"]) == ("final", "approve")
    assert _current(pg) == [(12.0, A)]


def test_the_accepted_value_of_a_conflict_comes_back(run_store, pg, settings):  # AC-15f
    _run(run_store, pg, 12.0, run_id="r1")
    _run(run_store, pg, 13.0, run_id="r2")
    [(key, _, _)] = _items(pg, "r2")
    _decide(run_store, "approve", run_id="r2", key=key)
    assert _current(pg) == [(13.0, A)]
    reopen(run_store, "r2", key, BOB, settings=settings)
    assert _current(pg) == [(12.0, AUTO)]
    _decide(run_store, "reject", run_id="r2", key=key)
    assert _current(pg) == [(12.0, AUTO)]


def test_a_value_kept_in_a_conflict_and_reopened_is_asked_again(run_store, pg, settings):
    _run(run_store, pg, 12.0, run_id="r1")
    _run(run_store, pg, 13.0, run_id="r2")
    [(key, _, _)] = _items(pg, "r2")
    _decide(run_store, "reject", run_id="r2", key=key)
    reopen(run_store, "r2", key, BOB, settings=settings)
    _run(run_store, pg, 13.0, run_id="r3")
    assert len(_items(pg, "r3")) == 1


def test_a_computed_value_is_current_again_with_its_input(run_store, pg, settings):  # AC-15g
    cid = computed._write(run_store, pg)
    key = f"LEI:X:a:{computed.D}"
    _decide(run_store, "reject", key=key)
    assert computed._current(pg, cid, "c") == []
    reopen(run_store, "r1", key, BOB, settings=settings)
    assert computed._current(pg, cid, "c") == [(1, AUTO)]


def test_a_computed_value_waits_for_its_last_rejected_input(run_store, pg, settings):
    cid = computed._write(run_store, pg, inputs=("a", "b"))
    a, b = (f"LEI:X:{f}:{computed.D}" for f in ("a", "b"))
    _decide(run_store, "reject", key=a)
    _decide(run_store, "reject", key=b)
    reopen(run_store, "r1", a, BOB, settings=settings)
    assert computed._current(pg, cid, "c") == []
    reopen(run_store, "r1", b, BOB, settings=settings)
    assert computed._current(pg, cid, "c") == [(1, AUTO)]


def test_a_fact_from_another_run_since_stays(run_store, pg, settings):
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "reject")
    _run(run_store, pg, 14.0, run_id="r2")
    reopen(run_store, "r1", KEY, BOB, settings=settings)
    assert _current(pg) == [(14.0, AUTO)]


def test_a_reopen_takes_back_only_the_decision_it_names(run_store, pg, settings):  # AC-14b
    _run(run_store, pg, 12.0, run_id="r1", route="review")
    _decide(run_store, "approve")
    at = get_item(run_store, "r1", KEY, BOB).decided_at
    _decide(run_store, "reject")
    with pytest.raises(DecisionError) as refused:
        reopen(run_store, "r1", KEY, BOB, settings=settings, at=at)
    assert refused.value.status == 409
    assert effective_decisions(run_store, "r1")[KEY]["decision"] == "reject"
