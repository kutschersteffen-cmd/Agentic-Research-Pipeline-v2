"""Sector schemas, slice 3 over the API: a project flow carries activity codes (AC-56), the company ledger's segments tab reads
the published segment revenue (AC-57, AC-101)."""

# ruff: noqa: F401, F811 - the fixtures are imported from the slice 1 tests
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import update

from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.observations import ObservationIn, record
from arp.db.session import transaction
from arp.presets.registry import install_preset
from tests.test_argus_projects_api import PROJECTS, _company, _copy, client, run_store, settings

FY25 = date(2025, 12, 31)


def _obs(cid, field_id, basis, value, *, run_id="r1", unit=None, scale=1.0):
    return ObservationIn(
        company_id=cid, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=FY25, basis=basis, value=value,
        unit=unit, canonical_value=float(value) * scale, canonical_unit=unit and unit.split()[0], value_state=m.ValueState.FOUND,
        route=m.Route.AUTO_ACCEPT, run_id=run_id)


def _facts(cid, group, a, b, *, prefix="", run_id="r1"):
    with transaction() as s:
        if s.get(m.Run, run_id) is None:
            s.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.PENDING))
            s.flush()
        record(s, [
            _obs(cid, f"{prefix}seg_revenue_group", "", group, run_id=run_id), _obs(cid, f"{prefix}seg_revenue_external", "segment:A", a, run_id=run_id),
            _obs(cid, f"{prefix}seg_revenue_external", "segment:B", b, run_id=run_id),
            _obs(cid, f"{prefix}seg_nace_share_pct", "segment:A nace:35.11", 100, run_id=run_id),
            _obs(cid, f"{prefix}seg_nace_share_pct", "segment:B nace:23.51", 100, run_id=run_id)])


def test_ac56_a_project_flow_carries_the_activity_codes(client, settings):  # AC-56
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = install_preset("sch_sector_kpis", registry)
    assert _copy(client, registry.release(saved.schema_id, saved.version, "approver")).status_code == 200
    cid = _company("Power Cement")
    with transaction() as s:
        s.execute(update(m.Company).where(m.Company.id == uuid.UUID(cid)).values(isic_code="3510"))
    _facts(uuid.UUID(cid), 1000, 880, 120)
    client.patch(f"{PROJECTS}/esg", json={"universe": [cid]})
    flow = client.post(f"{PROJECTS}/esg/flows").json()
    (company,) = flow["companies"]
    assert company["isic_code"] == "3510" and any(c.startswith("2394") for c in company["activity_codes"])


def test_ac57_the_segments_tab_shows_the_published_segment_revenue(client, settings):  # AC-57
    cid = _company("Segmented")
    _facts(uuid.UUID(cid), 100, 60, 50)
    content = client.get(f"/api/companies/{cid}/ledger", params={"tab": "segments"}).json()["content"]
    assert content["fy"] == 2025
    assert content["axes"] == [{"axis": "segment", "fy": 2025, "items": [{"name": "A", "value": 60, "share_pct": 60.0}, {"name": "B", "value": 50, "share_pct": 50.0}]}]


def test_ac101_a_renamed_segment_of_a_later_project_run_replaces_the_old_one(client, settings):  # AC-101
    cid = _company("Renamed")
    _facts(uuid.UUID(cid), 100, 60, 50)
    with transaction() as s:
        s.add(m.Run(run_id="r2", run_type="extraction", status=m.RunStatus.PENDING))
        s.flush()
        record(s, [_obs(uuid.UUID(cid), "esg__seg_revenue_external", "segment:Power A", 60, run_id="r2"),
                   _obs(uuid.UUID(cid), "esg__seg_revenue_external", "segment:B", 50, run_id="r2")])
        s.execute(update(m.FieldDefinition).where(m.FieldDefinition.field_id == "esg__seg_revenue_external")
                  .values(definition=m.FieldDefinition.definition.concat({"source_field_id": "seg_revenue_external"})))
    items = client.get(f"/api/companies/{cid}/ledger", params={"tab": "segments"}).json()["content"]["axes"][0]["items"]
    assert [(i["name"], i["value"]) for i in items] == [("Power A", 60), ("B", 50)]


def _segments_tab(client, cid):
    return client.get(f"/api/companies/{cid}/ledger", params={"tab": "segments"}).json()["content"]


def test_a_segment_carries_the_unit_it_was_printed_in(client, settings):  # review blocker 1
    cid = _company("Scaled")
    with transaction() as s:
        s.add(m.Run(run_id="r1", run_type="extraction", status=m.RunStatus.PENDING))
        s.flush()
        record(s, [
            _obs(uuid.UUID(cid), "seg_revenue_group", "", 11, unit="EUR billion", scale=1e9),
            _obs(uuid.UUID(cid), "seg_revenue_external", "segment:A", 6000, unit="EUR million", scale=1e6),
            _obs(uuid.UUID(cid), "seg_revenue_external", "segment:B", 5000, unit="EUR million", scale=1e6)])
    items = _segments_tab(client, cid)["axes"][0]["items"]
    assert items == [{"name": "A", "value": 6000, "share_pct": 54.5, "unit": "EUR million"},
                     {"name": "B", "value": 5000, "share_pct": 45.5, "unit": "EUR million"}]


def test_ac86_the_published_facts_of_an_add_on_copy_show_the_same_items(client, settings):  # AC-86
    cid = _company("Addon")
    _facts(uuid.UUID(cid), 100, 60, 50, prefix="esg__a1__")
    with transaction() as s:
        for field_id in ("seg_revenue_group", "seg_revenue_external", "seg_nace_share_pct"):
            s.execute(update(m.FieldDefinition).where(m.FieldDefinition.field_id == f"esg__a1__{field_id}")
                      .values(definition=m.FieldDefinition.definition.concat({"source_field_id": field_id})))
    items = _segments_tab(client, cid)["axes"][0]["items"]
    assert [(i["name"], i["value"]) for i in items] == [("A", 60), ("B", 50)]
