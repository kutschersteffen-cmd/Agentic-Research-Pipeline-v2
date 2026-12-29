"""Evidence chain, slice 2 (spec evidence-chain-pilot): the trail of a value names its model calls and what it was published as."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import insert, select, update

from arp.db import models as m
from arp.db.company_view import trail
from arp.db.observations import ObservationIn, record
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.db.trace_models import ModelCall
from arp.publish.release import publish_run, withdraw
from arp.schemas.common import RunManifest
from tests.test_publish_observation_pg import DAY, _observe, blobs, company, store  # noqa: F401  (fixtures)
from tests.test_publish_release_pg import BOB

pytestmark = pytest.mark.usefixtures("pg")

ASKED = datetime(2026, 1, 1, 10, 42, tzinfo=UTC)


@pytest.fixture
def rs(pg, tmp_path):
    return RunStore(pg, tmp_path / "runs")


def _versions(observation_id: int) -> list:
    with transaction() as s:
        return trail(s, s.scalars(select(m.CompanyFact.id).where(m.CompanyFact.observation_id == observation_id)).first()).versions


def _next_version(observation_id: int, value, *, of: int | None = None) -> None:
    """What a decision does to a stored value: closes the open version and opens one, of the same observation or of `of`."""
    f, now = m.CompanyFact, datetime.now(UTC)
    with transaction() as s:
        old = s.scalars(select(f).where(f.observation_id == observation_id, f.valid_to.is_(None))).one()
        old.valid_to = now
        s.flush()
        s.add(f(company_id=old.company_id, field_id=old.field_id, period_end=old.period_end, basis=old.basis, value=value,
                status="approved", observation_id=of or observation_id, valid_from=now))


def _link(observation_id: int, *, deleted: str, stored: str) -> None:
    """Two linked calls: the one with the role `stored` exists, the other was deleted."""
    call = {"model": "m1", "prompt_version": "p1"}
    with transaction() as s:
        run_id = s.get(m.FieldObservation, observation_id).run_id
        row = ModelCall(run_id=run_id, attempt_no=1, company_key="c1", stage="extract", role=stored, field_ids=["f1"], system="", prompt="p", **call)
        s.add(row)
        s.flush()
        s.execute(insert(m.ObservationCall), [
            {"observation_id": observation_id, "call_id": call_id, "role": role, "called_at": ASKED, **call}
            for call_id, role in ((row.call_id, stored), (row.call_id + 1, deleted))])


def test_the_calls_come_in_order_and_say_which_one_was_deleted(rs, company):  # AC-23  # noqa: F811
    observation = _observe(rs, company, "r1", 1, 1000)
    _link(observation, stored="extractor", deleted="verifier")
    [version] = _versions(observation)
    first, second = version.calls
    assert version.calls_state == "linked" and second.call_id == first.call_id + 1
    assert first.model_dump(exclude={"call_id"}) == {
        "role": "extractor", "model": "m1", "prompt_version": "p1", "called_at": ASKED, "available": True}
    assert (second.role, second.available) == ("verifier", False)


def test_the_newest_version_of_a_value_shows_its_calls_and_its_release(store, rs, blobs, company):  # AC-24  # noqa: F811
    observation = _observe(rs, company, "r1", 1, 1000)
    _link(observation, stored="extractor", deleted="verifier")
    _next_version(observation, 1000)
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    older, newer = _versions(observation)
    assert (older.calls_state, older.calls, older.published) == ("same_as_newer", [], [])
    assert newer.calls_state == "linked" and len(newer.calls) == 2
    [published] = newer.published
    assert (published.version, published.restored, published.withdrawn_at) == (1, False, None)


def test_a_release_stands_under_the_value_it_published(store, rs, blobs, company):  # AC-25  # noqa: F811
    observation = _observe(rs, company, "r1", 1, 1000)
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    _next_version(observation, 1100)
    published, edited = _versions(observation)
    assert [p.version for p in published.published] == [1] and edited.published == []


def test_a_release_of_another_value_or_period_is_left_out(store, rs, blobs, company):  # noqa: F811
    observation = _observe(rs, company, "r1", 1, 1000)
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    with transaction() as s:
        s.execute(update(m.CompanyFact).values(period_end=date(2023, 12, 31)))
    assert [v.published for v in _versions(observation)] == [[]]


def test_a_withdrawal_shows_on_the_withdrawn_and_on_the_restored_version(store, rs, blobs, company):  # AC-26, AC-27  # noqa: F811
    first = _observe(rs, company, "r1", 1, 1000)
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    second = _observe(rs, company, "r2", 2, 1100, doc="d2")
    _next_version(first, 1100, of=second)  # a person decided for the second run's value
    [release] = publish_run(store, rs, "r2", principal=BOB, blob_store=blobs).releases
    withdraw(store, release.release_id, reason="wrong document", principal=BOB)
    shown = {v.observation.id: v.published for v in _versions(first)}
    assert [(p.version, p.restored, p.withdrawn_at) for p in shown[first]] == [(1, False, None), (3, True, None)]
    [withdrawn] = shown[second]
    assert withdrawn.version == 2 and withdrawn.withdrawn_at is not None and not withdrawn.restored


@pytest.mark.parametrize("run_type, source_kind, state", [
    ("extraction", "extraction", "not_recorded"),  # AC-29
    ("extraction", "xbrl", "none"), ("theme", "extraction", "none"), (None, "manual", "none")])  # AC-28
def test_a_value_without_calls_says_whether_calls_are_missing(rs, company, run_type, source_kind, state):  # noqa: F811
    run_id = run_type and "r1"
    if run_id:
        rs.save_manifest(RunManifest(run_id=run_id, run_type=run_type, created_at="2026-01-01T00:00:00+00:00"))
    with transaction() as s:
        [observation] = record(s, [ObservationIn(
            company_id=company, field_id="f1", field_version=1, source_kind=m.SourceKind(source_kind), value=5, run_id=run_id,
            period_end=date.fromisoformat(DAY), value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT)])
    [version] = _versions(observation)
    assert (version.calls_state, version.calls, version.published) == (state, [], [])
