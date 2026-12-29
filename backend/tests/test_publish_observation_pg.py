"""Evidence chain, slice 1 (spec evidence-chain-pilot): a published version names the stored value it comes from."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select, update

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.observations import ObservationIn, record
from arp.db.postgres_models import PublishedFactModel
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.job_runtime.review_queue import append_decision
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.publish.facts import PublishStore
from arp.publish.release import publish_run, withdraw
from arp.schemas.common import Citation, RunManifest
from arp.schemas.review import ReviewDecision
from tests.test_publish_release_pg import BOB, HASH, ORIG, _field

pytestmark = pytest.mark.usefixtures("pg")

DAY = "2024-12-31"


@pytest.fixture
def company():
    with transaction() as s:
        return ensure_universe_company(s, "c1", name="Acme AG")


@pytest.fixture
def store(pg):
    return PublishStore(pg)


@pytest.fixture
def rs(pg, tmp_path):
    return RunStore(pg, tmp_path / "runs")


@pytest.fixture
def blobs(tmp_path):
    blobs = LocalBlobStore(tmp_path / "blobs")
    for doc, data in ORIG.items():
        blobs.put(HASH[doc], data)
    return blobs


def _observe(rs, company, run_id: str, day: int, value, doc="d1", route="auto_accept", period=DAY, unit="EUR") -> int | None:
    """A finished run with one value, stored as a run stores it. Returns the observation's id, None when none was stored."""
    rs.save_manifest(RunManifest(run_id=run_id, run_type="extraction", created_at=f"2026-01-{day:02d}T00:00:00+00:00"))
    rs.append_result(run_id, {"company_id": "c1", "issuer_key": str(company), "issuer_scheme": "INTERNAL",
                              "fields": [_field(value, period=period, doc=doc, route=route)]})
    with transaction() as s:
        return record(s, [ObservationIn(
            company_id=company, field_id="f1", field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=date.fromisoformat(DAY),
            value=value, value_state=m.ValueState.FOUND, unit=unit, route=m.Route(route), run_id=run_id)])[0]


def _published() -> list[tuple]:
    f = PublishedFactModel
    with transaction() as s:
        return [tuple(r) for r in s.execute(select(f.version, f.period_end, f.observation_id).order_by(f.version))]


def test_a_published_value_names_the_observation_of_its_run(store, rs, blobs, company):  # AC-13
    observation = _observe(rs, company, "r1", 1, 1000)
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    assert observation and _published() == [(1, DAY, observation)]


def test_a_corrected_period_still_names_the_value_as_the_run_found_it(store, rs, blobs, company):  # AC-14
    observation = _observe(rs, company, "r1", 1, 1000, route="review")
    append_decision(rs, "r1", ReviewDecision(
        item_key=f"{company}:f1:{DAY}", decision="correct", reason_code="wrong_period", reviewer="Bob", user_id="u_bob", role="approver",
        snapshot_id="s", step="first", corrected_value={"value": 1000, "period_end": "2023-12-31"},
        correction_citation=Citation(doc_id="d1", doc_type="10-K", quote="1000", grounded=True, content_key=HASH["d1"])))
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    assert _published() == [(1, "2023-12-31", observation)]


@pytest.mark.parametrize("changed", [False, True])
def test_a_run_that_stored_nothing_names_the_accepted_value_only_while_it_is_the_same(store, rs, blobs, company, changed):  # AC-15, AC-16
    accepted = _observe(rs, company, "r1", 1, 1000)
    assert _observe(rs, company, "r2", 2, 1000) is None  # the accepted value again
    if changed:
        with transaction() as s:
            s.execute(update(m.CompanyFact).values(value=1100))
    publish_run(store, rs, "r2", principal=BOB, blob_store=blobs)
    assert _published() == [(1, DAY, None if changed else accepted)]


def test_the_accepted_value_in_another_unit_is_not_named(store, rs, blobs, company):
    _observe(rs, company, "r1", 1, 1000, unit="USD")
    with transaction() as s:
        s.execute(update(m.FieldObservation).values(run_id=None))  # the run that is published stored no value of its own
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    assert _published() == [(1, DAY, None)]


def test_a_period_that_is_no_date_does_not_stop_the_release(store, rs, blobs, company):
    _observe(rs, company, "r1", 1, 1000, route="review", period="FY2024")
    append_decision(rs, "r1", ReviewDecision(
        item_key=f"{company}:f1:FY2024", decision="correct", reason_code="wrong_period", reviewer="Bob", user_id="u_bob", role="approver",
        snapshot_id="s", step="first", corrected_value={"value": 1000, "period_end": "2023-12-31"},
        correction_citation=Citation(doc_id="d1", doc_type="10-K", quote="1000", grounded=True, content_key=HASH["d1"])))
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    assert _published() == [(1, "2023-12-31", None)]


def test_a_restored_version_names_the_observation_it_had(store, rs, blobs, company):  # AC-17
    first = _observe(rs, company, "r1", 1, 1000)
    publish_run(store, rs, "r1", principal=BOB, blob_store=blobs)
    second = _observe(rs, company, "r2", 2, 1100, doc="d2")
    [release] = publish_run(store, rs, "r2", principal=BOB, blob_store=blobs).releases
    withdraw(store, release.release_id, reason="wrong document", principal=BOB)
    assert _published() == [(1, DAY, first), (2, DAY, second), (3, DAY, first)] and first != second
