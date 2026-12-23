"""Spec sector-schemas, slice 1: `origin_facts` finds published facts under the id a field had in the first schema copied."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import update

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.observations import ObservationIn, record
from arp.db.origin_facts import origin_facts
from arp.db.session import transaction

FY24 = date(2024, 12, 31)


def _obs(cid, field_id, value, status=m.Route.AUTO_ACCEPT):
    return ObservationIn(
        company_id=cid, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=FY24, value=value,
        value_state=m.ValueState.FOUND, route=status)


def test_a_copy_is_found_by_the_original_id_and_the_newest_fact_wins(pg):
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        record(s, [_obs(cid, "seg", 1), _obs(cid, "esg__seg", 2), _obs(cid, "other__seg", 3, m.Route.REVIEW)])
        s.execute(update(m.FieldDefinition).where(m.FieldDefinition.field_id.in_(["esg__seg", "other__seg"]))
                  .values(definition=m.FieldDefinition.definition.concat({"source_field_id": "seg"})))
    with transaction(pg) as s:  # the copy's fact was published last
        s.execute(update(m.CompanyFact).where(m.CompanyFact.field_id == "esg__seg").values(valid_from=m.CompanyFact.valid_from + timedelta(seconds=1)))
    facts = origin_facts({"seg"}, [cid])
    assert [(f.origin_id, f.field_id, f.value) for f in facts] == [("seg", "esg__seg", 2)]  # the pending copy is not published


def test_no_company_gives_no_facts(pg):
    assert origin_facts({"seg"}, []) == []
