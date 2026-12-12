"""PR 5 empirical hardening tests grounded in the 6-company FY2025 filing evaluation.

Covers:
1. Pre-OCR decorative color photo / section-divider gate (`pdf_router.classify_pdf_page`).
2. Sentence-scoped, subject-bound epistemic negation guard (`checks.modality`).
3. Atomic multi-clause query decomposition (`retrieval.evidence.decompose_long_query`).
4. ESRS E1-6 & EU Taxonomy table-to-facts normalizer + `MATH_RESTATEMENT_ASYMMETRY_09` (`checks.climate_math`).
5. Complete 4-pillar Cement & Chemicals barriers (incl. Economics `CEM-E1`/`CHM-E1`) and
   revenue/asset materiality-weighted regional barrier aggregation (`transition.engine`).
"""

from __future__ import annotations

from dataclasses import dataclass

from arp.checks.climate_math import (
    ClimateFinancialFacts,
    extract_climate_facts_from_tables,
    run_climate_math_checks,
)
from arp.checks.modality import check_boolean_modality, classify_modality_for_field
from arp.domains.transition.engine import (
    ActionLever,
    AssessmentPlan,
    BarrierPillar,
    EntityProfile,
    EvidenceRef,
    ScoringConfig,
    assess_integrated,
    compute_overall_score,
    pack_for_theme,
)
from arp.ingestion.markdown_tables import extract_markdown_table_spans
from arp.ingestion.pdf_router import classify_pdf_page, preset_config
from arp.retrieval.evidence import EvidenceRequest, _dedup_queries, decompose_long_query
from arp.schemas.common import DocType
from arp.schemas.datapoints import (
    CheckOutcome,
    Citation,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    ValueState,
)


@dataclass
class _FakeRect:
    width: float = 595.0
    height: float = 842.0


class _FakePage:
    def __init__(self, *, text: str = "", images: list[dict] | None = None, drawings: int = 0) -> None:
        self.rect = _FakeRect()
        self._text = text
        self._images = images or []
        self._drawings = drawings

    def get_text(self, mode: str = "text"):
        if mode == "words":
            return [(10.0, 10.0, 40.0, 20.0, tok) for tok in self._text.split()]
        return self._text

    def get_image_info(self, xrefs: bool = False):  # noqa: ARG002
        return self._images

    def get_cdrawings(self):
        return [{"items": [1]}] * self._drawings


def test_decorative_fullbleed_color_photo_skips_ocr_while_grayscale_scan_routes_to_ocr() -> None:
    cfg = preset_config("high_recall")
    # Enel-style full-bleed RGB JPEG corporate divider photo -> skip OCR
    photo_page = _FakePage(
        text="5.",
        images=[{"bbox": (0.0, 0.0, 595.0, 842.0), "colorspace": 3, "bpc": 8, "ext": "jpeg"}],
    )
    r_photo = classify_pdf_page(photo_page, cfg, page_number=100)
    assert r_photo.route == "empty"
    assert r_photo.decorative_photo is True

    # Real grayscale scanned document -> still routes to OCR
    scan_page = _FakePage(
        text="",
        images=[{"bbox": (20.0, 20.0, 575.0, 820.0), "colorspace": 1, "bpc": 1, "ext": "png"}],
    )
    r_scan = classify_pdf_page(scan_page, cfg, page_number=101)
    assert r_scan.route == "scanned"
    assert r_scan.decorative_photo is False


def test_sentence_scoped_negation_allows_affirmative_target_alongside_unrelated_disclaimer() -> None:
    # Real Air Liquide p.319-320 pattern: affirmative Scope 3 disclosure + adjacent disclaimer
    quote = (
        "Total gross Scope 3 GHG emissions amounted to 24.25 million tCO2e in 2025. "
        "The Group does not report Category 15 financed emissions as not applicable."
    )
    assert classify_modality_for_field(quote, ["scope", "emissions"]) == "HISTORICAL_FACT"

    spec = FieldDefinition(
        field_id="tp_emissions_scope3",
        name="Scope 3 emissions disclosed",
        description="Whether the company reports gross Scope 3 GHG emissions.",
        extraction_instructions="Extract true if gross Scope 3 GHG emissions are disclosed.",
        data_type=FieldDataType.BOOLEAN,
        indicator_kind="walk",
    )
    field = ExtractedField(
        field_id=spec.field_id,
        field_name=spec.name,
        confidence=0.95,
        value=True,
        value_state=ValueState.FOUND,
        citations=[Citation(doc_id="d1", doc_type=DocType.ANNUAL_REPORT_10K, page=319, quote=quote, span_text=quote, grounded=True)],
    )
    results = {r.check_id: r for r in check_boolean_modality(spec, field, None)}  # type: ignore[arg-type]
    assert results["modality.negation_contradiction"].outcome == CheckOutcome.PASS

    # Genuine negation on the target subject still triggers BLOCK FAIL
    neg_quote = "The Group does not report Scope 3 GHG emissions and targets have not been set."
    neg_field = ExtractedField(
        field_id=spec.field_id,
        field_name=spec.name,
        confidence=0.95,
        value=True,
        value_state=ValueState.FOUND,
        citations=[Citation(doc_id="d1", doc_type=DocType.ANNUAL_REPORT_10K, page=12, quote=neg_quote, span_text=neg_quote, grounded=True)],
    )
    neg_results = {r.check_id: r for r in check_boolean_modality(spec, neg_field, None)}  # type: ignore[arg-type]
    assert neg_results["modality.negation_contradiction"].outcome == CheckOutcome.FAIL


def test_atomic_query_decomposition_splits_long_multiclause_questions_only() -> None:
    short_q = "Scope 1 and Scope 2 gross GHG emissions 2025"
    assert decompose_long_query(short_q) == []

    long_q = (
        "Does the company report a renewable energy strategy and activities, "
        "covering renewable electricity sourcing, PPAs, and on-site generation targets?"
    )
    parts = decompose_long_query(long_q)
    assert 2 <= len(parts) <= 3
    assert any("renewable energy strategy" in p.lower() for p in parts)
    assert any("renewable electricity sourcing" in p.lower() for p in parts)

    req = EvidenceRequest(company_id="c1", query=long_q)
    fused_queries = _dedup_queries(req)
    assert len(fused_queries) >= 3
    assert fused_queries[0] == long_q


def test_table_to_facts_normalizer_and_restatement_asymmetry_rule() -> None:
    # Real Air Liquide p.319 ESRS E1-6 table (tCO2eq -> auto-normalized to MtCO2e)
    md = (
        "Gross Scopes 1, 2 & 3 and Total GHG Emissions\n"
        "| Metric (tCO2eq) | 2024 | 2025 |\n"
        "| --- | ---: | ---: |\n"
        "| Gross Scope 1 GHG Emissions (tCO2eq) | 14,868,470 | 14,590,300 |\n"
        "| Gross Scope 2 GHG Emissions (Market-based) (tCO2eq) | 20,064,140 | 19,599,000 |\n"
        "| Total Gross Indirect (Scope 3) GHG Emissions (tCO2eq) | 23,243,928 | 24,252,478 |\n"
        "| Total GHG Emissions (Market-based) (tCO2eq) | 58,176,538 | 58,441,778 |\n"
    )
    spans = extract_markdown_table_spans(md)
    facts = extract_climate_facts_from_tables(md, spans)
    assert facts.scope1_mt == 14.5903
    assert facts.scope2_mt == 19.599
    assert facts.scope3_mt == 24.2525
    assert facts.total_ghg_mt == 58.4418

    # Asymmetric restatement (Scope 1/2 restated, Scope 3 not restated) -> WARN
    facts_asym = facts.model_copy(
        update={
            "scope12_restated": True,
            "scope3_restated": False,
            "restatement_reason": "perimeter changes without Scope 3 restatement",
        }
    )
    findings = {f.rule_id: f for f in run_climate_math_checks(facts_asym)}
    assert findings["MATH_SCOPE_ADD_01"].severity == "PASS"
    assert findings["MATH_RESTATEMENT_ASYMMETRY_09"].severity == "WARN"

    # Consistent restatement (Holcim Amrize spin-off) -> PASS
    facts_sym = ClimateFinancialFacts(
        scope12_restated=True,
        scope3_restated=True,
        restatement_reason="North America Amrize spin-off",
    )
    sym_findings = {f.rule_id: f for f in run_climate_math_checks(facts_sym)}
    assert sym_findings["MATH_RESTATEMENT_ASYMMETRY_09"].severity == "PASS"


def test_cement_chemicals_four_pillar_barriers_and_materiality_weighted_regions() -> None:
    pack = pack_for_theme("climate_transition")
    codes = {ind.code for ind in pack.barrier_indicators}
    assert {"CEM-R1", "CEM-T1", "CEM-D1", "CEM-E1", "CHM-R1", "CHM-T1", "CHM-D1", "CHM-E1"} <= codes

    ev = EvidenceRef(
        document_id="holcim_2025",
        document_name="holcim_2025.pdf",
        page_number=85,
        verbatim_quote="Kiln CCS rollout",
        confidence=0.9,
    )
    lever = ActionLever(
        lever_id="lev_ccs",
        name="European Kiln CCS",
        action_type="cement.ccus",
        linked_target_id="t1",
        status="implemented",
        start_year=2025,
        end_year=2030,
        expected_impact=5.0,
        evidence=ev,
    )

    # With 2% US sales office (< 5% materiality threshold), immaterial US L-barriers are gated out
    plan_immaterial_us = AssessmentPlan(
        topic_id="climate_transition",
        entity=EntityProfile(
            entity_id="holcim",
            name="Holcim Ltd",
            sector="Cement",
            reporting_year=2025,
            consolidation_boundary="operational_control",
            operating_regions=["European Union", "United States"],
            region_weights={"European Union": 0.98, "United States": 0.02},
        ),
        levers=[lever],
    )
    res_gated = assess_integrated(plan_immaterial_us, pack)
    assert res_gated.lever_assessments[0].regions_evaluated == ["European Union"]
    assert res_gated.pillar_feasibility_scores[BarrierPillar.ECONOMICS] == 100.0  # CEM-E1 EU is H (+4 USD/t)
    ov_gated = compute_overall_score(res_gated, ScoringConfig())
    assert ov_gated.barrier_cap == 100.0

    # With 40% material US footprint, US CEM-R1 (L) enters, lowering regulation score and activating cap
    plan_material_us = AssessmentPlan(
        topic_id="climate_transition",
        entity=EntityProfile(
            entity_id="hei",
            name="Heidelberg Materials AG",
            sector="Cement",
            reporting_year=2025,
            consolidation_boundary="operational_control",
            operating_regions=["European Union", "United States"],
            region_weights={"European Union": 0.60, "United States": 0.40},
        ),
        levers=[lever],
    )
    res_material = assess_integrated(plan_material_us, pack)
    assert set(res_material.lever_assessments[0].regions_evaluated) == {"European Union", "United States"}
    assert (res_material.pillar_feasibility_scores[BarrierPillar.REGULATION] or 100.0) < (
        res_gated.pillar_feasibility_scores[BarrierPillar.REGULATION] or 0.0
    )
    ov_material = compute_overall_score(res_material, ScoringConfig())
    assert ov_material.barrier_cap is not None and ov_material.barrier_cap <= 70.0
