"""Unit & golden tests for Slice 3 (PR 3): Epistemic Modality Guard, Climate Math Checks, Markdown/XLSX Tables & Golden Eval.

Covers AC-14a..AC-17b, AC-27, AC-39 from docs/superpowers/specs/2026-12-12-transition-pipeline-v2.md.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import arp.checks  # noqa: F401 - ensures Layer 2 checks are registered
from arp.checks.climate_math import ClimateFinancialFacts, run_climate_math_checks
from arp.checks.modality import classify_modality
from arp.checks.runner import CheckContext, check_record
from arp.cli.golden_set import golden_set_app
from arp.grounding import ground_citations
from arp.ingestion.markdown_tables import extract_markdown_table_spans
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import (
    CheckOutcome,
    DataPointSchema,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    Severity,
    ValueState,
)
from arp.schemas.review import ReasonCode
from arp.transition_data.presets.plan import build_transition_plan_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_CASES_PATH = REPO_ROOT / "backend" / "tests" / "golden" / "transition_plan" / "basf_hm_2025_cases.json"
HM_CORPUS_PATH = REPO_ROOT / "backend" / "tests" / "golden" / "transition_plan" / "corpus" / "heidelberg_materials_fy2025.md"


def _make_ctx(spec: FieldDefinition, field: ExtractedField, doc: SourceDocument) -> CheckContext:
    return CheckContext(
        company=CompanyRef(company_id="c1", name="Test Corp"),
        issuer_key="c1",
        schema=DataPointSchema(name="test", fields=[spec]),
        documents_by_id={doc.doc_id: doc},
        record_fields=[field],
    )


# ---------------------------------------------------------------------------
# AC-14a, AC-14b, AC-15a, AC-15b: Epistemic modality & negation checks
# ---------------------------------------------------------------------------


async def test_negation_contradiction_blocks_and_routes_to_review():  # AC-14a, AC-14b
    quote = "The company does not currently have a validated net-zero target."
    assert classify_modality(quote) == "NEGATION"
    spec = FieldDefinition(
        field_id="tp_walk_1",
        name="A_ambition_3",
        description="Net zero target",
        data_type=FieldDataType.BOOLEAN,
        extraction_instructions="Yes/No",
        indicator_kind="walk",
    )
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="Report", full_text=quote)
    [cit] = ground_citations([Citation(doc_id="d1", doc_type=DocType.SUSTAINABILITY_REPORT, quote=quote)], {"d1": doc})
    assert cit.grounded is True
    field = ExtractedField(
        field_id="tp_walk_1",
        field_name="A_ambition_3",
        value=True,
        value_state=ValueState.FOUND,
        confidence=0.95,
        grounded=True,
        citations=[cit],
    )
    ctx = _make_ctx(spec, field, doc)
    out = await check_record(ctx.schema, [field], ctx)
    neg = next(c for c in out[0].checks if c.check_id == "modality.negation_contradiction")
    assert neg.layer == 2
    assert neg.outcome == CheckOutcome.FAIL
    assert neg.severity == Severity.BLOCK
    assert ReasonCode.CHECK_FAILED in out[0].review_reasons


async def test_aspiration_only_warns_on_walk_but_not_on_talk():  # AC-15a, AC-15b
    quote = "We aim to explore potential electrification pathways."
    assert classify_modality(quote) == "ASPIRATION"
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="Report", full_text=quote)
    [cit] = ground_citations([Citation(doc_id="d1", doc_type=DocType.SUSTAINABILITY_REPORT, quote=quote)], {"d1": doc})

    walk_spec = FieldDefinition(
        field_id="f_walk", name="walk_ind", description="d", data_type=FieldDataType.BOOLEAN,
        extraction_instructions="i", indicator_kind="walk",
    )
    walk_field = ExtractedField(
        field_id="f_walk", field_name="walk_ind", value=True, value_state=ValueState.FOUND,
        confidence=0.9, grounded=True, citations=[cit],
    )
    walk_out = await check_record(DataPointSchema(name="s", fields=[walk_spec]), [walk_field], _make_ctx(walk_spec, walk_field, doc))
    asp_walk = next(c for c in walk_out[0].checks if c.check_id == "modality.aspiration_only_walk")
    assert asp_walk.layer == 2
    assert asp_walk.outcome == CheckOutcome.FAIL
    assert asp_walk.severity == Severity.WARN

    talk_spec = FieldDefinition(
        field_id="f_talk", name="talk_ind", description="d", data_type=FieldDataType.BOOLEAN,
        extraction_instructions="i", indicator_kind="talk",
    )
    talk_field = ExtractedField(
        field_id="f_talk", field_name="talk_ind", value=True, value_state=ValueState.FOUND,
        confidence=0.9, grounded=True, citations=[cit],
    )
    talk_out = await check_record(DataPointSchema(name="s", fields=[talk_spec]), [talk_field], _make_ctx(talk_spec, talk_field, doc))
    asp_talk = next(c for c in talk_out[0].checks if c.check_id == "modality.aspiration_only_walk")
    assert asp_talk.outcome in (CheckOutcome.PASS, CheckOutcome.NOT_APPLICABLE)


# ---------------------------------------------------------------------------
# AC-16a..AC-16e: 5 deterministic climate-accounting math checks
# ---------------------------------------------------------------------------


def _by_rule(findings):
    return {f.rule_id: f for f in findings}


def test_climate_math_scope_additivity():  # AC-16a
    ok = _by_rule(run_climate_math_checks(ClimateFinancialFacts(scope1_mt=16.5, scope2_mt=1.8, scope3_mt=92.94, total_ghg_mt=111.24)))
    assert ok["MATH_SCOPE_ADD_01"].severity == "PASS"

    bad = _by_rule(run_climate_math_checks(ClimateFinancialFacts(scope1_mt=16.5, scope2_mt=1.8, scope3_mt=92.94, total_ghg_mt=90.0)))
    assert bad["MATH_SCOPE_ADD_01"].severity == "CRITICAL"


def test_climate_math_taxonomy_revenue():  # AC-16b
    ok = _by_rule(run_climate_math_checks(ClimateFinancialFacts(taxonomy_turnover_denom_m=59657.0, fs_revenue_m=59657.0)))
    assert ok["MATH_TAX_REV_02"].severity == "PASS"

    bad = _by_rule(run_climate_math_checks(ClimateFinancialFacts(taxonomy_turnover_denom_m=50000.0, fs_revenue_m=59657.0)))
    assert bad["MATH_TAX_REV_02"].severity == "CRITICAL"


def test_climate_math_taxonomy_capex_ratio():  # AC-16c
    res = _by_rule(run_climate_math_checks(ClimateFinancialFacts(taxonomy_aligned_capex_m=22.0, mgmt_green_capex_m=600.0)))
    assert res["MATH_TAX_CAPEX_04"].severity == "WARN"
    assert res["MATH_TAX_CAPEX_04"].ratio == 27.3


def test_climate_math_icp_ets_band():  # AC-16d
    low = _by_rule(run_climate_math_checks(ClimateFinancialFacts(icp_eur=10.0)))
    assert low["MATH_ICP_ETS_07"].severity == "WARN"

    ok = _by_rule(run_climate_math_checks(ClimateFinancialFacts(icp_eur=85.0)))
    assert ok["MATH_ICP_ETS_07"].severity == "PASS"


def test_climate_math_scale_unit_slip():  # AC-16e
    res = _by_rule(run_climate_math_checks(ClimateFinancialFacts(fs_revenue_m=59657.0, taxonomy_turnover_denom_m=59657000.0)))
    assert res["MATH_SCALE_UNIT_08"].severity == "CRITICAL"


# ---------------------------------------------------------------------------
# AC-17a & AC-17b: BASF & Heidelberg Materials FY2025 golden eval + CLI
# ---------------------------------------------------------------------------


def test_golden_set_transition_plan_cli_passes():  # AC-17a
    res = CliRunner().invoke(
        golden_set_app,
        [
            "transition-plan",
            "--cases", str(GOLDEN_CASES_PATH),
            "--min-accuracy", "0.9375",
            "--min-recall3", "0.90",
            "--min-grounding", "0.90",
        ],
    )
    assert res.exit_code == 0, res.output
    payload = json.loads(res.output)
    assert payload["total_cases"] == 16
    assert payload["accuracy"] >= 0.9375
    assert payload["recall_at_3"] >= 0.90
    assert payload["grounding"] >= 0.90


async def test_heidelberg_p121_negation_trap_triggers_block_review():  # AC-17b
    corpus = HM_CORPUS_PATH.read_text(encoding="utf-8")
    quote = "Company-wide net-zero 2050 GHG targets covering all business lines have not been set"
    assert quote in corpus

    schema = build_transition_plan_schema()
    spec = next(f for f in schema.fields if f.name == "A_ambition_3")
    doc = SourceDocument(
        doc_id="hm_fy2025", company_id="HEI", doc_type=DocType.SUSTAINABILITY_REPORT,
        title="Heidelberg Materials FY2025", full_text=corpus,
    )
    [cit] = ground_citations([Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=quote)], {doc.doc_id: doc})
    assert cit.grounded is True

    field = ExtractedField(
        field_id=spec.field_id,
        field_name=spec.name,
        value=True,
        value_state=ValueState.FOUND,
        confidence=0.92,
        grounded=True,
        citations=[cit],
    )
    ctx = CheckContext(
        company=CompanyRef(company_id="HEI", name="Heidelberg Materials AG"),
        issuer_key="HEI",
        schema=schema,
        documents_by_id={doc.doc_id: doc},
        record_fields=[field],
    )
    out = await check_record(schema, [field], ctx)
    neg = next(c for c in out[0].checks if c.check_id == "modality.negation_contradiction")
    assert neg.outcome == CheckOutcome.FAIL
    assert neg.severity == Severity.BLOCK
    assert ReasonCode.CHECK_FAILED in out[0].review_reasons


# ---------------------------------------------------------------------------
# AC-39: Markdown & openpyxl XLSX table-cell fallback grounding
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "## Sheet: Taxonomy\nActivity | CapEx\nCement | 22.0",
    "| Activity | CapEx |\n| --- | --- |\n| Cement | 22.0 |",
])
def test_markdown_and_xlsx_table_cell_fallback_grounding(text: str):  # AC-39
    spans = extract_markdown_table_spans(text)
    assert len(spans) == 1
    assert len(spans[0].cells) == 1
    cell = spans[0].cells[0]
    assert text[cell.char_start : cell.char_end] == "22.0"
    assert cell.row_label == "Cement"
    assert cell.col_label == "CapEx"

    doc = SourceDocument(
        doc_id="tbl_doc", company_id="c1", doc_type=DocType.OTHER,
        title="Taxonomy", full_text=text, table_spans=spans,
    )
    [cit] = ground_citations([Citation(doc_id="tbl_doc", doc_type=DocType.OTHER, quote="Cement | 22.0")], {"tbl_doc": doc})
    assert cit.grounded is True
    assert cit.table_ref is not None
    assert cit.table_ref.row_label == "Cement"
    assert cit.table_ref.col_label == "CapEx"
