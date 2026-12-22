"""Spec sector-schemas, slice 3: `activity_codes` and the one-run-per-year rule over the published facts of `sch_segment_revenue`."""

from __future__ import annotations

from datetime import date

from sqlalchemy import update

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.observations import ObservationIn, record
from arp.db.origin_facts import activity_codes, segment_facts
from arp.db.session import transaction

FY25 = date(2025, 12, 31)


def _run(s, run_id):
    s.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.PENDING))
    s.flush()


def _obs(cid, field_id, basis, value, *, run_id="r1", route=m.Route.AUTO_ACCEPT):
    return ObservationIn(
        company_id=cid, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=FY25, basis=basis, value=value,
        canonical_value=float(value), value_state=m.ValueState.FOUND, route=route, run_id=run_id)


def _segments(pg, group, a, b, *, b_share_route=m.Route.AUTO_ACCEPT):
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        _run(s, "r1")
        record(s, [
            _obs(cid, "seg_revenue_group", "", group), _obs(cid, "seg_revenue_external", "segment:A", a),
            _obs(cid, "seg_revenue_external", "segment:B", b), _obs(cid, "seg_nace_share_pct", "segment:A nace:35.11", 100),
            _obs(cid, "seg_nace_share_pct", "segment:B nace:23.51", 100, route=b_share_route)])
    return cid


def test_ac53_a_small_segment_gives_no_activity_code(pg):  # AC-53
    cid = _segments(pg, 1000, 950, 50)
    codes = activity_codes([cid])[cid]
    assert any(c.startswith("351") for c in codes) and not any(c.startswith("2394") for c in codes)


def test_ac54_a_segment_of_twelve_percent_gives_one(pg):  # AC-54
    cid = _segments(pg, 1000, 880, 120)
    codes = activity_codes([cid])[cid]
    assert any(c.startswith("351") for c in codes) and any(c.startswith("2394") for c in codes)
    assert not any(c.startswith("2394") for c in activity_codes([cid], min_pct=15)[cid])  # the share is a setting


def test_ac55_a_share_that_is_not_published_counts_for_nothing(pg):  # AC-55
    cid = _segments(pg, 1000, 880, 120, b_share_route=m.Route.REVIEW)
    assert not any(c.startswith("2394") for c in activity_codes([cid]).get(cid, []))


def test_a_company_without_segment_facts_has_no_codes(pg):
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "empty")
    assert activity_codes([cid]) == {} and segment_facts([]) == []


def test_ac101_facts_of_an_older_run_are_ignored(pg):  # AC-101: a renamed segment is not counted twice
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        _run(s, "r1")
        _run(s, "r2")
        record(s, [_obs(cid, "seg_revenue_external", "segment:Grid", 60), _obs(cid, "seg_revenue_external", "segment:Generation", 50)])
    with transaction(pg) as s:  # a later run of a project copy: its own field id
        record(s, [_obs(cid, "esg__seg_revenue_external", "segment:Power Grid", 60, run_id="r2"),
                   _obs(cid, "esg__seg_revenue_external", "segment:Generation", 50, run_id="r2")])
        s.execute(update(m.FieldDefinition).where(m.FieldDefinition.field_id == "esg__seg_revenue_external")
                  .values(definition=m.FieldDefinition.definition.concat({"source_field_id": "seg_revenue_external"})))
    assert sorted((f.basis, f.value) for f in segment_facts([cid])) == [("segment:Generation", 50), ("segment:Power Grid", 60)]


def test_a_value_a_later_run_read_again_is_kept(pg):  # the same field: the unchanged fact stays under the older run, the run's result lists it
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        _run(s, "r1")
        _run(s, "r2")
        record(s, [_obs(cid, "seg_revenue_external", "segment:Grid", 60), _obs(cid, "seg_revenue_external", "segment:Generation", 50)])
    with transaction(pg) as s:
        record(s, [_obs(cid, "seg_revenue_external", "segment:Power Grid", 60, run_id="r2"),
                   _obs(cid, "seg_revenue_external", "segment:Generation", 50, run_id="r2")])  # the second stores nothing
        s.add(m.RunResult(run_id="r2", result_key="acme", company_id=cid, result={"fields": [
            {"field_id": "seg_revenue_external", "period_end": "2025-12-31", "basis": b, "value": v}
            for b, v in (("segment:Power Grid", 60), ("segment:Generation", 50))]}))
    assert sorted((f.basis, f.value) for f in segment_facts([cid])) == [("segment:Generation", 50), ("segment:Power Grid", 60)]


def test_a_value_the_newest_run_read_differently_is_not_mixed_with_the_older_one(pg):  # one run per year
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        _run(s, "r1")
        _run(s, "r2")
        record(s, [_obs(cid, "seg_revenue_external", "segment:Grid", 60), _obs(cid, "seg_revenue_external", "segment:Generation", 50)])
    with transaction(pg) as s:  # the later run: Power Grid is published, Generation 20 waits for review
        record(s, [_obs(cid, "seg_revenue_external", "segment:Power Grid", 60, run_id="r2"),
                   _obs(cid, "seg_revenue_external", "segment:Generation", 20, run_id="r2", route=m.Route.REVIEW)])
        s.add(m.RunResult(run_id="r2", result_key="acme", company_id=cid, result={"fields": [
            {"field_id": "seg_revenue_external", "period_end": "2025-12-31", "basis": b, "value": v}
            for b, v in (("segment:Power Grid", 60), ("segment:Generation", 20))]}))
    assert sorted((f.basis, f.value) for f in segment_facts([cid])) == [("segment:Power Grid", 60)]


def test_without_published_group_revenue_there_are_no_activity_codes(pg):
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        _run(s, "r1")
        record(s, [_obs(cid, "seg_revenue_external", "segment:A", 880), _obs(cid, "seg_nace_share_pct", "segment:A nace:35.11", 100)])
    assert activity_codes([cid]) == {}


def test_a_value_a_person_edited_stays_when_a_later_run_reads_the_original_again(pg):  # review: edited values
    with transaction(pg) as s:
        cid = ensure_universe_company(s, "acme")
        _run(s, "r1")
        _run(s, "r2")
        record(s, [_obs(cid, "seg_revenue_external", "segment:Grid", 60), _obs(cid, "seg_revenue_external", "segment:Generation", 50)])
        s.execute(update(m.CompanyFact).where(m.CompanyFact.field_id == "seg_revenue_external", m.CompanyFact.basis == "segment:Generation")
                  .values(value=55, canonical_value=55, status=m.FactStatus.EDITED))
    with transaction(pg) as s:  # the later run reads the original 50 again, and a new segment
        record(s, [_obs(cid, "seg_revenue_external", "segment:Power Grid", 60, run_id="r2"),
                   _obs(cid, "seg_revenue_external", "segment:Generation", 50, run_id="r2")])
        s.add(m.RunResult(run_id="r2", result_key="acme", company_id=cid, result={"fields": [
            {"field_id": "seg_revenue_external", "period_end": "2025-12-31", "basis": b, "value": v}
            for b, v in (("segment:Power Grid", 60), ("segment:Generation", 50))]}))
    assert sorted((f.basis, f.value) for f in segment_facts([cid])) == [("segment:Generation", 55), ("segment:Power Grid", 60)]
