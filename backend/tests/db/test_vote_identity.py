"""Proposal identity must survive persistence, review and rejected requeues."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import Insert, event, select

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.observations import queue_item, record
from arp.db.session import transaction
from arp.db.to_observations import to_observations
from arp.schemas.common import RunManifest


@pytest.fixture
def company(pg, run_store):
    run_store.save_manifest(RunManifest(run_id="r", run_type="proxy_voting"))
    with transaction(pg) as s:
        return ensure_universe_company(s, "acme")


def _vote(number="3/a"):
    return {"proposal": {"meeting_id": "M", "proposal_number": number}, "policy_recommendation": {"vote": "for"}}


def _store(s, company, *numbers, run="r", legacy=False):
    ballot = {"votes": [_vote(n) for n in numbers]}
    observations = to_observations("proxy_voting", company, run, ballot, trial=False)
    if legacy:
        observations[0].field_id = "vote:M:3_a"
    return record(s, observations)


def _queue(s, company, payload, key="item", observation_id=None):
    return queue_item(s, "r", key, payload, company_id=company, observation_id=observation_id, queued_at=datetime.now(UTC))


def _snapshot(s):
    s.flush()
    s.expire_all()
    return [s.execute(select(table).order_by(*table.primary_key)).all()
            for table in (m.ReviewItem.__table__, m.ReviewItemObservation.__table__)]


def _reject(s, company, payload, **kwargs):
    with s.begin_nested():
        before = _snapshot(s)
        with pytest.raises(ValueError, match="^vote_identity_conflict$"):
            _queue(s, company, payload, **kwargs)
        assert _snapshot(s) == before


def test_distinct_votes_link_only_the_requested_proposal(pg, company):
    with transaction(pg) as s:
        slash, space = _store(s, company, "3/a", "3 a")
        item = _queue(s, company, _vote())
    with transaction(pg) as s:
        assert s.get(m.FieldObservation, slash).field_id == "vote:M:3%2Fa"
        assert s.get(m.FieldObservation, space).field_id == "vote:M:3%20a"
        assert s.get(m.ReviewItem, item).observation_id == slash
        assert s.scalars(select(m.ReviewItemObservation.observation_id)).all() == [slash]
        _reject(s, company, _vote("3 a"))
        assert _queue(s, company, _vote(), observation_id=slash) == item


def test_concurrent_first_insert_keeps_the_winning_proposal(pg, company):
    with transaction(pg) as s:
        slash, _ = _store(s, company, "3/a", "3 a")

    winning_snapshot = None
    with transaction(pg) as loser, loser.begin_nested():
        @event.listens_for(loser.connection(), "before_execute")
        def insert_winner(conn, statement, multiparams, params, execution_options):
            nonlocal winning_snapshot
            if not isinstance(statement, Insert) or statement.table.name != m.ReviewItem.__tablename__:
                return
            # The loser has already checked for a prior item and is about to insert.
            with transaction(pg) as winner:
                _queue(winner, company, _vote())
                winning_snapshot = _snapshot(winner)

        with pytest.raises(ValueError, match="^vote_identity_conflict$"):
            _queue(loser, company, _vote("3 a"))
        assert _snapshot(loser) == winning_snapshot

    with transaction(pg) as s:
        assert _snapshot(s) == winning_snapshot
        assert s.scalars(select(m.ReviewItemObservation.observation_id)).all() == [slash]


def test_legacy_observation_is_neither_reused_nor_rewritten(pg, company):
    with transaction(pg) as s:
        (legacy,) = _store(s, company, "3/a", legacy=True)
        old = select(m.FieldObservation.__table__).where(m.FieldObservation.id == legacy)
        original = s.execute(old).one()
        _reject(s, company, _vote())
        (fresh,) = _store(s, company, "3/a")
        _reject(s, company, {**_vote(), "field_id": "vote:M:3_a"})
        _reject(s, company, _vote(), observation_id=legacy)
        item = _queue(s, company, _vote())
    with transaction(pg) as s:
        assert s.execute(old).one() == original
        assert s.get(m.ReviewItem, item).observation_id == fresh != legacy


def test_legacy_review_can_link_to_new_observation_of_the_same_raw_proposal(pg, company, run_store):
    with transaction(pg) as s:
        (legacy,) = _store(s, company, "3/a", legacy=True)
        (fresh,) = _store(s, company, "3/a")
        previous = {"field_id": "vote:M:3_a"}
        item = _queue(s, company, previous, observation_id=legacy)
        _reject(s, company, _vote())
        # Simulate a historical item with both the raw identity and the old explicit field.
        s.get(m.ReviewItem, item).payload = {**previous, **_vote()}
    run_store.append_review_item("r", {"item_key": "item", "company_id": str(company), **_vote()})
    with transaction(pg) as s:
        assert s.get(m.ReviewItem, item).observation_id == fresh
        assert s.scalars(select(m.ReviewItemObservation.observation_id)).all() == [fresh]


def test_supplied_observation_must_match_company_run_and_proposal(pg, company, run_store):
    run_store.save_manifest(RunManifest(run_id="other", run_type="proxy_voting"))
    with transaction(pg) as s:
        other = ensure_universe_company(s, "other")
        slash, space = _store(s, company, "3/a", "3 a")
        (wrong_company,) = _store(s, other, "3/a")
        (wrong_run,) = _store(s, company, "3/a", run="other")
        for wrong in (wrong_company, wrong_run, space):
            _reject(s, company, _vote(), observation_id=wrong)
        _queue(s, company, _vote(), observation_id=slash)
        _reject(s, other, _vote())


def test_company_key_links_all_review_rows_only_for_whole_records(pg, company):
    with transaction(pg) as s:
        ids = _store(s, company, "1", "2")
        whole = {"company_id": "acme"}
        _reject(s, company, {**whole, **_vote()}, key="acme")
        item = _queue(s, company, whole, key="acme")
    with transaction(pg) as s:
        assert s.get(m.ReviewItem, item).observation_id is None
        assert sorted(s.scalars(select(m.ReviewItemObservation.observation_id))) == ids
