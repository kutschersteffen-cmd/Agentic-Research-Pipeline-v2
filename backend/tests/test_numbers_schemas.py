"""Spec sector-schemas, slice 4: `sch_transition_numbers` and `sch_nature_numbers` (AC-59 to AC-63)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.extraction import pipeline
from arp.ingestion.registry import DocumentSourceRegistry
from arp.presets.nature_numbers import SCHEMA_ID as NATURE_ID
from arp.presets.nature_numbers import build_nature_numbers_schema
from arp.presets.transition_numbers import SCHEMA_ID as TRANSITION_ID
from arp.presets.transition_numbers import VOTE_FACT_FIELD_IDS, build_transition_numbers_schema
from arp.schemas.datapoints import FieldQuality, FieldStatus
from tests.postgres_helpers import pg_dsn  # noqa: F401  (the pg fixture of the pipeline tests)
from tests.test_computed_fields import COMPANY, _Docs, _row, _settings

TRANSITION, NATURE = build_transition_numbers_schema(), build_nature_numbers_schema()

# the field lists of the spec, in its order
SPEC_TRANSITION_IDS = [
    'tn_near_kind', 'tn_near_target_year', 'tn_near_base_year', 'tn_near_reduction_pct', 'tn_near_scopes',
    'tn_near_coverage_pct', 'tn_near_base_emissions', 'tn_near_current_emissions', 'tn_near_annual_rate_pct',
    'tn_near_actual_rate_pct', 'tn_near_path_gap_pct', 'tn_netzero_year', 'tn_levers_reduction',
    'tn_capex_transition_planned', 'tn_capex_transition_invested', 'tn_capex_total', 'tn_capex_share_pct', 'tn_offsets_used',
    'tn_removals', 'tn_assurance', 'tn_framework_aligned', 'tp_h_scope1_emissions',
    'tp_h_scope2_emissions', 'tp_h_scope3_emissions', 'tn_netzero_target', 'tn_interim_target', 'tn_scope12_disclosed',
    'tn_scope3_disclosed',
]
SPEC_NATURE_IDS = [
    'na_sites_total', 'na_sites_sensitive', 'na_sensitive_distance_km', 'na_area_total', 'na_area_sensitive',
    'na_land_converted', 'na_land_restored', 'na_water_withdrawal', 'na_water_discharge', 'na_water_consumption',
    'na_water_withdrawal_stress', 'na_water_stress_share_pct', 'na_nox_t', 'na_sox_t', 'na_pm_t', 'na_nitrogen_water_t',
    'na_phosphorus_water_t', 'na_waste_total_t', 'na_waste_recovered_t', 'na_waste_disposed_t', 'na_waste_hazardous_t',
    'na_revenue_at_risk', 'na_revenue', 'na_capex_nature', 'na_fines', 'na_dcf_pct', 'na_tnfd_aligned',
    'nt_measure', 'nt_value', 'nt_base_year', 'nt_target_year',  # one entry per printed target (spec nine-fact-schemas)
]


def _released(schema):
    fields = [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]
    quality = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in fields}
    return schema.model_copy(update={"fields": fields, "release_flag": True}), quality


async def _extract(tmp_path, monkeypatch, schema, script):
    schema, quality = _released(schema)

    async def _stub(company_name, field, **_):
        return [_row(field.field_id, script[field.field_id])] if field.field_id in script else [_row(field.field_id, None)], False, []

    monkeypatch.setattr(pipeline, "extract_one_field", _stub)
    result = await pipeline._extract_company(
        COMPANY, schema, registry=DocumentSourceRegistry([_Docs()]), llm=None, settings=_settings(tmp_path), qualities=quality, run_id="r1")
    return {r.field_id: r for r in result.record.fields}


def test_ac59_the_presets_list_their_fields_in_order():  # AC-59
    client = TestClient(app)
    for preset_id, spec_ids in ((TRANSITION_ID, SPEC_TRANSITION_IDS), (NATURE_ID, SPEC_NATURE_IDS)):
        body = client.get(f"/api/extraction/presets/{preset_id}")
        assert body.status_code == 200, body.text
        assert [f["field_id"] for f in body.json()["fields"]] == spec_ids
    assert (len(SPEC_TRANSITION_IDS), len(SPEC_NATURE_IDS)) == (28, 31)


def test_a_target_field_says_which_target_it_is_about():
    """The model is asked one field at a time, so each field names the target itself; nature targets are a list, one entry per target."""
    near = [f for f in TRANSITION.fields if f.field_id.startswith("tn_near_") and f.computed_from is None]
    assert len(near) == 8 and all("nearest to 2030" in f.extraction_instructions for f in near)
    nature = [f for f in NATURE.fields if f.field_id.startswith("nt_")]
    assert len(nature) == 4 and all(f.object_type == "nature_goal" for f in nature)


def test_every_reference_of_a_field_exists_and_every_new_field_is_a_draft_for_review():
    for schema in (TRANSITION, NATURE):
        ids = {f.field_id for f in schema.fields}
        assert len(ids) == len(schema.fields)
        for f in schema.fields:
            c = f.check_config
            named = [*c.sum_of, *c.le_of, *([c.part_of] if c.part_of else []), *(f.computed_from.inputs if f.computed_from else []),
                     *(i for r in f.rules for i in r.inputs)]
            assert set(named) <= ids, f.field_id
            if not f.field_id.startswith("tp_h_") and f.object_type is None:  # a list follows the rules of the fact vocabularies
                assert f.required is False and f.high_risk is True


@pytest.mark.usefixtures("pg")
async def test_ac60_the_rates_of_a_target(tmp_path, monkeypatch):  # AC-60
    rows = await _extract(tmp_path, monkeypatch, TRANSITION, {
        "tn_near_base_year": 2020, "tn_near_base_emissions": 100, "tn_near_current_emissions": 80, "tn_near_reduction_pct": 50,
        "tn_near_target_year": 2030})
    assert rows["tn_near_annual_rate_pct"].value == pytest.approx(6.70, abs=0.005)
    assert rows["tn_near_actual_rate_pct"].value == pytest.approx(4.36, abs=0.005)
    assert rows["tn_near_path_gap_pct"].value == pytest.approx(6.67, abs=0.005)


@pytest.mark.usefixtures("pg")
async def test_ac61_a_net_zero_year_without_a_near_term_target(tmp_path, monkeypatch):  # AC-61
    rows = await _extract(tmp_path, monkeypatch, TRANSITION, {"tn_netzero_year": 2045})
    assert rows["tn_netzero_target"].value is True and rows["tn_interim_target"].value is False
    assert rows["tn_interim_target"].route == "review"


@pytest.mark.usefixtures("pg")
async def test_ac62_water_in_stress_cannot_exceed_the_water_withdrawn(tmp_path, monkeypatch):  # AC-62
    rows = await _extract(tmp_path, monkeypatch, NATURE, {"na_water_withdrawal": 1000, "na_water_withdrawal_stress": 1200})
    assert next(c for c in rows["na_water_withdrawal_stress"].checks if c.check_id == "plausibility.part_of_whole").outcome == "fail"
    assert rows["na_water_withdrawal_stress"].route == "review"


def test_ac63_the_vote_facts_are_fields_of_the_two_presets():  # AC-63
    assert VOTE_FACT_FIELD_IDS == {
        "net_zero_target": "tn_netzero_target", "interim_target": "tn_interim_target", "scope1_2_disclosed": "tn_scope12_disclosed",
        "scope3_disclosed": "tn_scope3_disclosed", "framework_aligned": "tn_framework_aligned", "tnfd_aligned": "na_tnfd_aligned"}
    ids = {f.field_id for f in [*TRANSITION.fields, *NATURE.fields]}
    assert set(VOTE_FACT_FIELD_IDS.values()) <= ids
