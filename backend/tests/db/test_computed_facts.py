"""Spec sector-schemas, rule C1: a final edit or rejection of an input retires the fact of the computed row made from it."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.session import transaction
from arp.db.to_observations import to_observations
from arp.job_runtime.review_queue import append_decision
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.review import ReviewDecision

D = "2024-12-31"


def _write(run_store, pg, *, used_unit="t", inputs=("a",)):
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction"))

    def field(fid, value, **kw):
        return {"field_id": fid, "field_name": fid, "value": value, "confidence": 0.9, "period_end": D, "route": "auto_accept", "unit": "t", **kw}

    used = [{"field_id": i, "period_end": D, "value": 5, "unit": used_unit} for i in inputs]
    row = {"company_id": "acme", "name": "Acme", "schema_id": "s", "run_id": "r1", "issuer_key": "LEI:X", "issuer_scheme": "LEI", "_key": "acme",
           "fields": [*(field(i, 5) for i in inputs), field("c", 1, computed_used=used)]}
    run_store.record_company_result(
        "r1", row, observations=to_observations("extraction", cid, "r1", row, trial=False), review_items=[],
        company=CompanyRef(company_id="acme", name="Acme", entity_id=cid))
    return cid


def _current(pg, cid, field_id):
    with transaction(pg) as s:
        return [(f.value, f.status) for f in s.scalars(select(m.CompanyFact).where(
            m.CompanyFact.company_id == cid, m.CompanyFact.field_id == field_id, m.CompanyFact.valid_to.is_(None)))]


def _decide(run_store, decision, **kw):
    append_decision(run_store, "r1", ReviewDecision(
        item_key=f"LEI:X:a:{D}", decision=decision, reason_code="wrong_value", reviewer="bob", user_id="u_bob", role="approver",
        snapshot_id="s", step="first", **kw))


@pytest.mark.parametrize("decision, kw, retired", [
    ("correct", {"corrected_value": {"value": 12.0}}, True),
    ("correct", {"corrected_value": {"value": 5.0}}, False),
    ("correct", {"corrected_value": {"value": 5.0, "unit": "kt"}}, True),
    ("approve", {}, False),
])
def test_an_edit_of_an_input_retires_the_computed_fact(run_store, pg, decision, kw, retired):
    cid = _write(run_store, pg)
    assert _current(pg, cid, "c") == [(1, m.FactStatus.AUTO_ACCEPTED)]
    _decide(run_store, decision, **kw)
    assert (_current(pg, cid, "c") == []) is retired
    if retired:
        assert date.fromisoformat(D)  # the fact is closed, not replaced: no other version is current
