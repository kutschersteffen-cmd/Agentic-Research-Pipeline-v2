
from arp.checks.plausibility import check_part_of_whole, check_sum_identity, check_sum_to_target
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.registry import DocumentSourceRegistry
from arp.normalise.value import typed_value
from arp.presets.green import GREEN_TABLE, build_green_schema, load_green_categories
from arp.presets.registry import PRESETS, install_preset
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import FieldStatus
from arp.schemas.template_fill import filled
from tests.test_checks_plausibility import _field, _run
from tests.test_extraction_pipeline import _UNSETTLED, _FixedDocSource, _settings

METRICS = ("revenue", "capex", "opex")
GREEN_IDS = [
    "renewable_energy", "energy_efficiency", "clean_transport", "green_buildings", "grids_storage",
    "hydrogen", "ccus", "low_carbon_materials", "circular_economy", "water_pollution",
]


def test_green_categories_table():
    cats = load_green_categories()
    assert [c.category_id for c in cats if c.kind == "green"] == GREEN_IDS
    assert [c.category_id for c in cats if c.kind == "transition"] == ["transition"]
    assert len(cats) == 11 and all(c.include and c.exclude and c.description and c.eu_objective for c in cats)


def test_schema_generated_from_table():
    schema = build_green_schema()
    assert schema.schema_id == "sch_green_lowcarbon" and PRESETS["sch_green_lowcarbon"]().fields == filled(build_green_schema()).fields
    by_id = {f.field_id: f for f in schema.fields}
    expected = []
    for m in METRICS:
        cats = [f"green_{m}_{c}" for c in GREEN_IDS]
        status = [f"green_{m}_eu_aligned", f"green_{m}_eu_eligible_not_aligned", f"green_{m}_eu_not_covered"]
        expected += [f"{m}_total", f"green_{m}_total", f"green_{m}_share_pct", f"transition_{m}_total", *cats, *status,
                     f"green_{m}_framework", f"green_{m}_definition"]
        total = by_id[f"green_{m}_total"].check_config
        assert total.sum_of == cats and total.part_of == f"{m}_total" and total.le_of == []
        nc = by_id[f"green_{m}_eu_not_covered"].check_config
        assert nc.sum_of == status[:2] and nc.sum_target_field == f"green_{m}_total"
        assert by_id[f"transition_{m}_total"].check_config.part_of == f"{m}_total"
        assert by_id[f"{m}_total"].check_config.non_negative
        assert all(by_id[f].check_config.part_of == f"green_{m}_total" for f in cats + status)
        assert by_id[f"green_{m}_framework"].allowed_values == [
            "own_definition", "eu_taxonomy", "icma_gbp", "climate_bonds", "china_catalogue", "other"]
    assert [f.field_id for f in schema.fields] == expected
    assert all(f.status == FieldStatus.DRAFT and not f.required for f in schema.fields)
    assert all(GREEN_TABLE in f.extraction_instructions for f in schema.fields)
    cats = {c.category_id: c for c in load_green_categories()}
    for m in METRICS:
        for cid in GREEN_IDS:
            text = by_id[f"green_{m}_{cid}"].extraction_instructions
            assert cats[cid].include in text and cats[cid].exclude in text
        t = by_id[f"transition_{m}_total"].extraction_instructions
        assert cats["transition"].include in t and cats["transition"].exclude in t
        for fid in (f"green_{m}_total", f"green_{m}_eu_aligned", f"green_{m}_eu_not_covered"):
            assert all(cats[c].exclude in by_id[fid].extraction_instructions for c in GREEN_IDS)
        assert cats["hydrogen"].exclude not in by_id[f"green_{m}_framework"].extraction_instructions
    assert "ISO 4217" in by_id["green_revenue_total"].extraction_instructions


def _f(field_id, value, period="2024-12-31", unit="EUR"):
    return {"field_id": field_id, "value": value, "canonical_value": value, "canonical_unit": unit, "period_end": period}


def _typed(unit_text, value):
    spec = next(f for f in build_green_schema().fields if f.field_id == "green_revenue_total")
    pv = PeriodValue(value=value, raw_value_text=f"{value}", unit_text=unit_text, period_text="FY2024")
    return typed_value(spec, pv, fiscal_year_end="12-31")


def test_currency_symbol_and_iso_code_share_canonical_unit():
    part, whole = _typed("€ million", 40), _typed("EUR million", 100)
    assert part.canonical_unit == whole.canonical_unit == "EUR" and part.canonical_value == 40_000_000
    spec = next(f for f in build_green_schema().fields if f.field_id == "green_revenue_renewable_energy")
    r = _run(check_part_of_whole, spec, _field(spec.field_id, part.canonical_value, unit=part.canonical_unit),
             [_field("green_revenue_total", whole.canonical_value, unit=whole.canonical_unit)])
    assert r.outcome == "pass"


def _split(not_covered):
    spec = next(f for f in build_green_schema().fields if f.field_id == "green_revenue_eu_not_covered")
    others = [_field("green_revenue_eu_aligned", 40, unit="EUR"), _field("green_revenue_eu_eligible_not_aligned", 30, unit="EUR"),
              _field("green_revenue_total", 100, unit="EUR")]
    field = _field(spec.field_id, not_covered, unit="EUR")
    return _run(check_sum_to_target, spec, field, others), _run(check_sum_identity, spec, field, others)


def test_eu_split_must_equal_green_total():
    target, identity = _split(20)
    assert (target.check_id, target.outcome) == ("sum_target", "fail") and identity.outcome == "not_applicable"
    assert _split(30)[0].outcome == "pass"


async def test_install_and_trial_run_smoke(pg, tmp_path, fake_llm):
    settings = _settings(tmp_path)
    schema = install_preset("sch_green_lowcarbon", SchemaRegistry())
    doc = SourceDocument(
        company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="ESG",
        full_text="Acme Corp report. In fiscal 2024 revenue from renewable energy was EUR 120 million; green capex "
                  "on grids and storage was EUR 40 million. Total revenue was EUR 900 million.",
    )
    n = 3 * len(schema.fields)
    llm = fake_llm({"ExtractionDraft": [ExtractionDraft(values=[], confidence=0.9)] * n,
                    "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")] * n,
                    "AdjudicatorOutput": [_UNSETTLED] * n})
    store = RunStore(pg, settings.runs_dir)
    company = CompanyRef(company_id="c1", name="Acme Corp", ticker="ACME")
    run_id = create_extraction_run(schema, [company], settings, store, trial=True)
    await execute_extraction_run(run_id, schema, [company], llm=llm, settings=settings, run_store=store,
                                 registry=DocumentSourceRegistry([_FixedDocSource([doc])]))
    assert store.load_manifest(run_id).status == "completed"
    (row,) = store.read_results(run_id)
    assert {f["field_id"] for f in row["fields"]} == {f.field_id for f in schema.fields}


def test_every_green_field_is_high_risk():
    assert not [f.field_id for f in build_green_schema().fields if not f.high_risk]


def test_every_green_field_bumped_to_v2():
    assert not [f.field_id for f in build_green_schema().fields if f.version < 2]


def test_green_reinstall_over_released_v1_succeeds(pg):
    # a deployment that released the preset before high_risk existed: v1 fields, not high_risk
    reg = SchemaRegistry(pg)
    old = build_green_schema().model_copy(deep=True)
    for f in old.fields:
        f.high_risk, f.version = False, 1
    s = reg.save(old)
    reg.release(s.schema_id, s.version)
    assert install_preset(build_green_schema().schema_id, reg).version == 2
