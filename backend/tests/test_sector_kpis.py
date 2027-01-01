"""Spec sector-schemas, slice 2: the `sch_sector_kpis` preset, default applicability, sector filter (AC-30..40, 102)."""

from __future__ import annotations

import pytest

from arp.checks.runner import CheckContext, check_record
from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.extraction import pipeline
from arp.ingestion.registry import DocumentSourceRegistry
from arp.planning.applicability import plan_fields
from arp.presets.registry import PRESETS, install_preset
from arp.presets.sector_kpis import SCHEMA_ID, SECTORS, build_sector_kpis_schema, sector_of
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import ApplicabilityRules, FieldQuality, FieldStatus, ValueState
from arp.transition_data.presets.delivery_kpis import build_transition_delivery_kpis_schema
from arp.transition_data.presets.plan import build_transition_plan_schema
from tests.postgres_helpers import pg_dsn  # noqa: F401  (the pg fixture of the pipeline tests)
from tests.test_computed_fields import COMPANY, _Docs, _row, _settings

SCHEMA = build_sector_kpis_schema()
IDS = [f.field_id for f in SCHEMA.fields]


def _company(**kw) -> CompanyRef:
    return CompanyRef(company_id="c1", name="Acme Corp", **kw)


def _released() -> tuple:
    fields = [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in SCHEMA.fields]
    quality = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in fields}
    return SCHEMA.model_copy(update={"fields": fields, "release_flag": True}), quality


# --- the preset -------------------------------------------------------------------------------------------------------

def test_the_preset_comes_after_the_six_existing_ones():
    assert list(PRESETS)[6] == SCHEMA_ID and len(PRESETS) == 20
    assert len(IDS) == 151 and IDS[0] == "tp_h_scope1_emissions" and len(set(IDS)) == 151
    assert len(SECTORS) == 16


@pytest.mark.usefixtures("pg")
def test_ac30_the_preset_is_saved_and_every_reference_exists():
    saved = install_preset(SCHEMA_ID, SchemaRegistry(get_settings().postgres_dsn))
    assert saved.schema_id == SCHEMA_ID and len(saved.fields) == 151
    ids = set(IDS)
    for f in SCHEMA.fields:
        c = f.check_config
        named = [*c.sum_of, *c.le_of, *([c.part_of] if c.part_of else []), *(f.computed_from.inputs if f.computed_from else []),
                 *(i for r in f.rules for i in r.inputs)]
        assert set(named) <= ids, f.field_id
        if f.field_id.startswith("sk_"):
            assert f.required is False and f.high_risk is True


def test_ac31_the_five_reused_fields_equal_their_presets():
    own = {f.field_id: f for f in SCHEMA.fields}
    sources = [*build_transition_plan_schema().fields, *build_transition_delivery_kpis_schema().fields]
    for fid in ("tp_h_scope1_emissions", "tc_alt_fuel_share_pct", "tc_saf_share_pct", "tc_fleet_lc_share_pct", "tc_ship_lc_fuel_share_pct"):
        assert own[fid] == next(f for f in sources if f.field_id == fid)


def test_every_field_has_a_sector_but_scope_1():
    assert sector_of(SCHEMA.fields[0]) is None
    assert {sector_of(f) for f in SCHEMA.fields[1:]} == {s["id"] for s in SECTORS}
    copy = SCHEMA.fields[1].model_copy(update={"field_id": "esg__" + SCHEMA.fields[1].field_id, "source_field_id": SCHEMA.fields[1].field_id})
    assert sector_of(copy) == "power"


# --- applicability ----------------------------------------------------------------------------------------------------

def _applicable(company: CompanyRef) -> list[str]:
    return [f.field_id for f in plan_fields(SCHEMA, company)[0]]


def test_ac32_a_power_company_gets_the_power_fields():
    power = [i for i in IDS if i.startswith("sk_power_")]
    assert len(power) == 18
    assert _applicable(_company(isic_code="3510")) == ["tp_h_scope1_emissions", *power]


def test_ac33_activity_codes_add_their_sectors():
    got = _applicable(_company(isic_code="3510", activity_codes=["0610"]))
    assert got == ["tp_h_scope1_emissions", *(i for i in IDS if i.startswith(("sk_power_", "sk_oilgas_")))]
    assert len([i for i in got if i.startswith("sk_oilgas_")]) == 11


def test_ac34_no_code_no_field():
    to_extract, skipped = plan_fields(SCHEMA, _company())
    assert to_extract == [] and len(skipped) == 151
    assert {s.verifier_notes for s in skipped} == {"no sector code"} and {s.value_state for s in skipped} == {ValueState.NOT_APPLICABLE}


def test_ac35_other_schemas_keep_their_rules():
    assert len(plan_fields(build_transition_delivery_kpis_schema(), _company())[0]) == 9


def test_default_applicability_with_include_only_filters_by_code():
    schema = SCHEMA.model_copy(update={"default_applicability": ApplicabilityRules(sector_codes=["351"])})
    assert plan_fields(schema, _company())[0] != []
    assert plan_fields(schema, _company(isic_code="6419"))[0] == []


# --- checks of the sector fields ---------------------------------------------------------------------------------------

CEMENT = {"sk_cement_clinker_t": 700, "sk_cement_cementitious_t": 1000}


async def _extract(tmp_path, monkeypatch, company_code, script):
    schema, quality = _released()
    company = COMPANY.model_copy(update={"isic_code": company_code})
    async def _stub(company_name, field, **_):
        return script.get(field.field_id, [_row(field.field_id, None)]), False, []

    monkeypatch.setattr(pipeline, "extract_one_field", _stub)
    result = await pipeline._extract_company(
        company, schema, registry=DocumentSourceRegistry([_Docs()]), llm=None, settings=_settings(tmp_path), qualities=quality,
        run_id="r1")
    return {f.field_id: next(r for r in result.record.fields if r.field_id == f.field_id) for f in schema.fields}


@pytest.mark.usefixtures("pg")
async def test_ac36_ac37_the_clinker_factor_rule(tmp_path, monkeypatch):
    def script(factor):
        return {**{k: [_row(k, v)] for k, v in CEMENT.items()}, "sk_cement_clinker_factor_pct": [_row("sk_cement_clinker_factor_pct", factor)]}

    ok = (await _extract(tmp_path, monkeypatch, "2394", script(70)))["sk_cement_clinker_factor_pct"]
    bad = (await _extract(tmp_path, monkeypatch, "2394", script(80)))["sk_cement_clinker_factor_pct"]
    rule = lambda r: next(c for c in r.checks if c.check_id == "rule.sk_cement_clinker_factor_pct_r1")  # noqa: E731
    assert rule(ok).outcome == "pass" and rule(bad).outcome == "fail" and bad.route == "review"


@pytest.mark.usefixtures("pg")
async def test_ac38_ac39_scope_1_per_tonne_of_fuel(tmp_path, monkeypatch):
    def script(fuel):
        return {"tp_h_scope1_emissions": [_row("tp_h_scope1_emissions", 3160)], "sk_air_fuel_t": [_row("sk_air_fuel_t", fuel)]}

    ok = await _extract(tmp_path, monkeypatch, "5110", script(1000))
    assert ok["sk_air_co2_per_fuel"].value == pytest.approx(3.16)
    assert next(c for c in ok["sk_air_co2_per_fuel"].checks if c.check_id == "plausibility.range").outcome == "pass"
    bad = await _extract(tmp_path, monkeypatch, "5110", script(1_000_000))
    assert next(c for c in bad["sk_air_co2_per_fuel"].checks if c.check_id == "plausibility.range").outcome == "fail"
    assert bad["sk_air_fuel_t"].route == "review" and "check:computed.sk_air_co2_per_fuel" in bad["sk_air_fuel_t"].route_reasons


# one check per sector: (check id, field, passing value, failing value, the whole a part is compared with)
CASES = {
    "power": ("plausibility.range", "sk_power_co2_intensity", 0.4, 3, None),
    "oilgas": ("plausibility.range", "sk_oilgas_methane_intensity_pct", 2, 120, None),
    "steel": ("plausibility.range", "sk_steel_co2_intensity", 1.9, 9, None),
    "cement": ("plausibility.range", "sk_cement_gross_intensity", 0.8, 3, None),
    "chem": ("plausibility.range", "sk_chem_hydrogen_lc_pct", 20, 150, None),
    "mining": ("plausibility.part_of_whole", "sk_mining_tailings_high_risk", 3, 30, ("sk_mining_tailings_sites", 10)),
    "air": ("plausibility.range", "sk_air_load_factor_pct", 80, 140, None),
    "ship": ("plausibility.part_of_whole", "sk_ship_cii_de", 3, 60, ("sk_ship_fleet", 40)),
    "auto": ("plausibility.range", "sk_auto_fleet_co2_eu", 0.00012, 0.5, None),
    "road": ("plausibility.part_of_whole", "sk_road_fleet_zero", 5, 500, ("sk_road_fleet_total", 100)),
    "realestate": ("plausibility.range", "sk_realestate_energy_intensity", 0.2, 5, None),
    "food": ("plausibility.range", "sk_food_palm_certified_pct", 60, 130, None),
    "fin": ("plausibility.range", "sk_fin_data_quality", 3, 9, None),
    "tech": ("plausibility.range", "sk_tech_pue", 1.3, 7, None),
    "health": ("plausibility.range", "sk_health_api_sites_ok_pct", 90, 140, None),
    "consumer": ("plausibility.range", "sk_consumer_plastic_recycled_pct", 30, 130, None),
}


async def _outcome(check_id, field, value, whole):
    rows = [_row(field, value)] + ([_row(whole[0], whole[1])] if whole else [])
    ctx = CheckContext(company=COMPANY, issuer_key="k", schema=SCHEMA, documents_by_id={}, record_fields=rows)
    out = await check_record(SCHEMA, rows, ctx)
    return next(c for r in out if r.field_id == field for c in r.checks if c.check_id == check_id).outcome


@pytest.mark.parametrize("sector", list(CASES))
async def test_ac40_one_check_per_sector_passes_and_fails(sector):
    check_id, field, good, bad, whole = CASES[sector]
    assert sector_of(next(f for f in SCHEMA.fields if f.field_id == field)) == sector
    assert (await _outcome(check_id, field, good, whole), await _outcome(check_id, field, bad, whole)) == ("pass", "fail")


# --- schema content -----------------------------------------------------------------------------------------------------

@pytest.mark.usefixtures("pg")
def test_ac102_a_changed_default_applicability_is_a_new_version():
    registry = SchemaRegistry(get_settings().postgres_dsn)
    first = install_preset(SCHEMA_ID, registry)
    assert install_preset(SCHEMA_ID, registry).version == first.version
    changed = SCHEMA.model_copy(update={"default_applicability": ApplicabilityRules(sector_codes=["351"], unknown_sector="include")})
    assert registry.save(changed).version == first.version + 1
