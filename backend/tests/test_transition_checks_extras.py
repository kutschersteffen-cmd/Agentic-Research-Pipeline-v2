"""Photo gate, sentence-scoped negation, query decomposition and table-to-facts (spec transition-pipeline-v2)."""
from __future__ import annotations

from dataclasses import dataclass

from arp.checks.climate_math import (
    ClimateFinancialFacts,
    run_climate_math_checks,
)
from arp.checks.modality import check_boolean_modality, classify_modality_for_field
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


def test_restatement_asymmetry_rule() -> None:
    # Air Liquide p.319, ESRS E1-6 (MtCO2e). Scope 1/2 restated, Scope 3 not -> WARN
    facts_asym = ClimateFinancialFacts(
        scope1_mt=14.5903, scope2_mt=19.599, scope3_mt=24.2525, total_ghg_mt=58.4418,
        scope12_restated=True, scope3_restated=False,
        restatement_reason="perimeter changes without Scope 3 restatement",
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
