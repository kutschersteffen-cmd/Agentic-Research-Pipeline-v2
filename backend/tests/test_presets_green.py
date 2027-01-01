
from arp.checks.plausibility import check_part_of_whole, check_sum_identity, check_sum_to_target
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.registry import DocumentSourceRegistry
from arp.normalise.value import typed_value
from arp.presets.eu_taxonomy import build_eu_taxonomy_schema
from arp.presets.green import GREEN_TABLE, build_green_schema, load_green_categories
from arp.presets.green_core import core_fields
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


CORE = [f"{x}{m}{y}" for m in METRICS for x, y in (("", "_total"), ("green_", "_total"), ("green_", "_share_pct"))] + [
    "eut_turnover_aligned_pct", "eut_capex_aligned_pct", "eut_opex_aligned_pct"]
ACTIVITY = ["ga_measure", "ga_amount", "ga_share_pct", "ga_framework", "ga_definition"]


def test_the_schema_is_the_core_and_the_list_of_activities():  # spec nine-fact-schemas, AC-7
    schema = build_green_schema()
    assert schema.schema_id == "sch_green_lowcarbon" and PRESETS["sch_green_lowcarbon"]().fields == filled(build_green_schema()).fields
    by_id = {f.field_id: f for f in schema.fields}
    for m in METRICS:
        total, share = by_id[f"green_{m}_total"].check_config, by_id[f"green_{m}_share_pct"].check_config
        assert total.part_of == f"{m}_total" and total.sum_of == total.le_of == []
        assert share.ratio_of == [f"green_{m}_total", f"{m}_total"]
        assert by_id[f"{m}_total"].check_config.non_negative and by_id[f"green_{m}_total"].check_config.non_negative
    assert [f.field_id for f in schema.fields] == CORE + ACTIVITY
    assert [(t.type_id, t.dated, t.doc_types) for t in schema.object_types] == [("green_activity", True, [])]
    assert [f.field_id for f in schema.fields if f.object_type == "green_activity"] == ACTIVITY
    assert by_id["ga_measure"].allowed_values == ["revenue", "capex", "opex"]
    assert all(f.status == FieldStatus.DRAFT and not f.required for f in schema.fields)
    assert "ISO 4217" in by_id["green_revenue_total"].extraction_instructions


def test_no_text_sorts_an_amount_into_our_categories():  # spec nine-fact-schemas, AC-7
    for f in PRESETS["sch_green_lowcarbon"]().fields:
        text = f"{f.description} {f.model_instructions}"
        assert not [w for w in (GREEN_TABLE, "criteria table", "category rules", "subtract") if w in text], f.field_id


def test_the_core_is_the_same_in_every_schema_that_holds_it():  # spec nine-fact-schemas, AC-29
    core = {f.field_id: f for f in PRESETS["sch_green_lowcarbon"]().fields if f.field_id in CORE}
    assert list(core) == CORE
    profile = {f.field_id: f for f in PRESETS["sch_company_profile"]().fields}
    taxonomy = {f.field_id: f for f in PRESETS["sch_eu_taxonomy"]().fields}
    assert all(profile[i] == f for i, f in core.items()) and all(taxonomy[i] == core[i] for i in CORE[-3:])


def _f(field_id, value, period="2024-12-31", unit="EUR"):
    return {"field_id": field_id, "value": value, "canonical_value": value, "canonical_unit": unit, "period_end": period}


def _typed(unit_text, value):
    spec = next(f for f in build_green_schema().fields if f.field_id == "green_revenue_total")
    pv = PeriodValue(value=value, raw_value_text=f"{value}", unit_text=unit_text, period_text="FY2024")
    return typed_value(spec, pv, fiscal_year_end="12-31")


def test_currency_symbol_and_iso_code_share_canonical_unit():
    part, whole = _typed("€ million", 40), _typed("EUR million", 100)
    assert part.canonical_unit == whole.canonical_unit == "EUR" and part.canonical_value == 40_000_000
    spec = next(f for f in build_green_schema().fields if f.field_id == "green_revenue_total")
    r = _run(check_part_of_whole, spec, _field(spec.field_id, part.canonical_value, unit=part.canonical_unit),
             [_field("revenue_total", whole.canonical_value, unit=whole.canonical_unit)])
    assert r.outcome == "pass"


def _split(not_eligible):
    spec = next(f for f in build_eu_taxonomy_schema().fields if f.field_id == "eut_turnover_not_eligible_pct")
    others = [_field("eut_turnover_aligned_pct", 40, unit="%"), _field("eut_turnover_eligible_not_aligned_pct", 30, unit="%")]
    field = _field(spec.field_id, not_eligible, unit="%")
    return _run(check_sum_to_target, spec, field, others), _run(check_sum_identity, spec, field, others)


def test_eu_split_must_equal_the_whole():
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


def test_every_core_field_is_high_risk():  # the rows of a list are checked by the list reader
    assert not [f.field_id for f in core_fields() if not f.high_risk]


def test_every_green_field_bumped_to_v2():
    assert not [f.field_id for f in PRESETS["sch_green_lowcarbon"]().fields if f.version < 2]


def test_green_reinstall_over_released_v1_succeeds(pg):
    # a deployment that released the preset before high_risk existed: v1 fields, not high_risk
    reg = SchemaRegistry(pg)
    old = build_green_schema().model_copy(deep=True)
    for f in old.fields:
        f.high_risk, f.version = False, 1
    s = reg.save(old)
    reg.release(s.schema_id, s.version)
    assert install_preset(build_green_schema().schema_id, reg).version == 2
