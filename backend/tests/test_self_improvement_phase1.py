"""Verification suite for Self-Improvement Cycle Phase 1 (AC-SI-1 through AC-SI-12).

Covers:
- Platform signal emitter, no-op default, exception safety, context propagation, capture_signals
- Deterministic diagnostic clustering & Markdown formatting
- PostgresSignalStore round-trip over JsonDocumentRepo (zero DDL migrations) & container wiring
- All 5 pipeline hooks (ingestion, retrieval, checks/climate math, transition feasibility, HITL review)
- Golden-set override promoter (`promote_overrides`) deduplication & holdout split immutability
- End-to-end CLI smoke for `arp diagnose-runs`
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from arp.checks.climate_math import ClimateFinancialFacts, run_climate_math_checks
from arp.checks.modality import check_boolean_modality
from arp.cli import app as cli_app
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.signal_store import SIGNAL_NAMESPACE, PostgresSignalStore
from arp.domains.transition.engine import (
    ActionLever,
    AssessmentPlan,
    EntityProfile,
    EvidenceRef,
    assess_integrated,
    pack_for_theme,
)
from arp.domains.transition.engine.feasibility import normalize_sector_for_pack
from arp.golden_set.promote import PromotedGoldenDataset, deterministic_split, promote_overrides
from arp.ingestion.local_files import _emit_hybrid_routing_signals
from arp.ingestion.pdf_router import PageRoute
from arp.platform.signals import (
    PipelineSignal,
    capture_signals,
    diagnose_signals,
    emit_signal,
    format_diagnostic_markdown,
    get_signal_sink,
    register_signal_sink,
    signal_context,
)
from arp.retrieval.evidence import EvidencePackage, EvidenceRequest, Passage, Scores, _dedup_queries, _emit_evidence_signals
from arp.review.decide import _emit_hitl_override_signal
from arp.runtime.container import wire
from arp.schemas.common import Citation, CompanyRef, DocType
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDataType, FieldDefinition, ValueState
from arp.schemas.review import DecisionKind, DecisionReason, ReviewDecision, field_item_key


def _test_dsn() -> str | None:
    return os.environ.get("ARP_POSTGRES_DSN")


def test_signal_emitter_noop_context_and_fault_isolation() -> None:
    """AC-SI-1, AC-SI-2, AC-SI-3: safe no-op, fault-isolated sink, ContextVar propagation."""
    prev_sink = get_signal_sink()

    class _BoomSink:
        def record(self, signal: PipelineSignal) -> None:
            raise RuntimeError("simulated database outage")

    register_signal_sink(_BoomSink())
    try:
        with capture_signals() as captured, signal_context(run_id="run-ctx", company_id="BASF", document_id="doc-1"):
            sig = emit_signal(stage="check", signal_type="modality_block_triggered", field_key="Ind_A_ambition_3", page=42)
        assert len(captured) == 1
        assert sig.run_id == "run-ctx"
        assert sig.company_id == "BASF"
        assert sig.document_id == "doc-1"
        assert sig.page == 42

        # Context cleanly restored after exiting signal_context
        with capture_signals() as outside:
            sig2 = emit_signal(stage="ingestion", signal_type="ocr_empty_page", page=7)
        assert outside[0].run_id == ""
        assert sig2.company_id == ""
    finally:
        register_signal_sink(prev_sink)


def test_diagnose_signals_clustering_ranking_and_markdown() -> None:
    """AC-SI-4: deterministic clustering, noise filtering, fix-layer assignment, Markdown rendering."""
    signals = [
        # 5 empty OCR pages on Enel -> systemic by occurrences >= 3
        *[
            PipelineSignal(
                stage="ingestion", signal_type="ocr_empty_page", severity="warn",
                run_id="run-1", company_id="ENEL", document_id="enel_2025.pdf", page=p,
            )
            for p in range(1, 6)
        ],
        # Low rerank on 4 companies -> systemic by unique_companies >= 3
        *[
            PipelineSignal(
                stage="retrieval", signal_type="low_rerank_score", severity="warn",
                run_id="run-1", company_id=co, field_key="Ind_A_accountability_21",
            )
            for co in ("BASF", "HM", "HOLCIM", "REPSOL")
        ],
        # Single critical climate math failure -> ranked by severity even if non-systemic
        PipelineSignal(
            stage="check", signal_type="climate_math_critical", severity="error",
            run_id="run-1", company_id="AIR_LIQUIDE", rule_id="MATH_SCALE_UNIT_08",
        ),
        # HITL overrides with modality reason -> mapped to 'check' fix layer & systemic by override_rate
        PipelineSignal(
            stage="review", signal_type="hitl_override", severity="warn",
            run_id="run-1", company_id="HM", field_key="Ind_A_ambition_3",
            payload={"reason_code": "modality_false_negative"},
        ),
        PipelineSignal(
            stage="review", signal_type="hitl_override", severity="warn",
            run_id="run-1", company_id="AIR_LIQUIDE", field_key="Ind_A_ambition_3",
            payload={"reason_code": "modality_false_negative"},
        ),
        # Info signal excluded by default
        PipelineSignal(
            stage="ingestion", signal_type="decorative_photo_skipped", severity="info",
            run_id="run-1", company_id="ENEL",
        ),
    ]

    report = diagnose_signals(signals, min_companies=3, min_occurrences=3, min_override_rate=0.15)
    assert report.total_signals == len(signals)
    assert report.actionable_signals == len(signals) - 1
    by_id = {c.cluster_id: c for c in report.clusters}

    ocr_cluster = by_id["ingestion:ocr_empty_page:*"]
    assert ocr_cluster.systemic is True
    assert ocr_cluster.occurrences == 5
    assert ocr_cluster.recommended_fix_layer == "parser"

    ret_cluster = by_id["retrieval:low_rerank_score:Ind_A_accountability_21"]
    assert ret_cluster.systemic is True
    assert ret_cluster.unique_companies == 4
    assert ret_cluster.recommended_fix_layer == "retrieval"

    hitl_cluster = by_id["review:hitl_override:Ind_A_ambition_3"]
    assert hitl_cluster.systemic is True
    assert hitl_cluster.recommended_fix_layer == "check"
    assert hitl_cluster.override_rate is not None and hitl_cluster.override_rate >= 0.15

    # Systemic clusters always sort ahead of non-systemic singletons
    systemic_flags = [c.systemic for c in report.clusters]
    assert systemic_flags == sorted(systemic_flags, reverse=True)

    md = format_diagnostic_markdown(report)
    assert "# Pipeline Diagnostic Triage Report" in md
    assert "`ocr_empty_page`" in md
    assert "`Ind_A_accountability_21`" in md


def test_all_five_pipeline_hooks_emit_typed_signals() -> None:
    """AC-SI-8: ingestion, retrieval, modality/math checks, transition feasibility, and HITL review hooks."""
    with capture_signals() as captured, signal_context(run_id="run-hooks", company_id="CO1"):
        # 1. Ingestion hook
        routes = [
            PageRoute(page_number=1, route="empty", chart_candidate=False, decorative_photo=True),
            PageRoute(page_number=2, route="scanned", chart_candidate=False),
        ]
        _emit_hybrid_routing_signals("sample.pdf", routes, [2], {2: "   "}, [5])

        # 2. Retrieval hooks (query_decomposed + zero_evidence + low_rerank_score)
        long_req = EvidenceRequest(
            company_id="CO1",
            query=(
                "Does the company disclose a net-zero greenhouse gas target across Scopes 1, 2 and 3; "
                "and whether executive remuneration is tied to interim decarbonization milestones?"
            ),
        )
        _dedup_queries(long_req)
        _emit_evidence_signals(
            long_req,
            EvidencePackage(profile="rerank", section_map=False, stages=["fulltext", "rerank"], fallbacks=[], passages=[]),
        )
        low_passage = Passage(
            chunk_id="c1", doc_id="d1", doc_type="annual_report_10k", section_id="s1", role="body",
            heading_path=[], page=12, char_start=0, char_end=10, text="sample",
            context_char_start=0, context_char_end=10, scores=Scores(rerank=-1.42),
        )
        _emit_evidence_signals(
            long_req,
            EvidencePackage(
                profile="rerank", section_map=False, stages=["fulltext", "rerank"], fallbacks=[], passages=[low_passage],
            ),
        )

        # 3. Modality + Climate Math hooks
        spec = FieldDefinition(
            field_id="Ind_A_icp",
            name="Internal Carbon Price",
            description="Does the company apply an internal carbon price?",
            data_type=FieldDataType.BOOLEAN,
            extraction_instructions="Extract boolean.",
        )
        neg_field = ExtractedField(
            field_id="Ind_A_icp",
            field_name="Internal Carbon Price",
            value=True,
            value_state=ValueState.FOUND,
            confidence=0.8,
            citations=[
                Citation(
                    doc_id="d1", doc_type=DocType.ANNUAL_REPORT_10K, page=45,
                    quote="The company does not currently have an internal carbon price.",
                    span_text="The company does not currently have an internal carbon price.",
                    grounded=True,
                )
            ],
        )
        check_boolean_modality(spec, neg_field, None)  # type: ignore[arg-type]
        run_climate_math_checks(ClimateFinancialFacts(scope12_restated=True, scope3_restated=False, restatement_reason="M&A"))

        # 4. Transition feasibility hooks (sector_fallback, unweighted_region, unmapped_action_lever)
        pack = pack_for_theme("climate_transition")
        normalize_sector_for_pack("Quantum Space Mining", pack)
        ev = EvidenceRef(
            document_id="doc-p1", document_name="doc.pdf", page_number=10, verbatim_quote="Custom lever", confidence=0.9,
        )
        plan = AssessmentPlan(
            topic_id="climate_transition",
            entity=EntityProfile(
                entity_id="CO1", name="TestCo", sector="cement",
                reporting_year=2025, consolidation_boundary="group",
                operating_regions=["European Union", "United States"], region_weights={},
            ),
            levers=[
                ActionLever(
                    lever_id="l1", name="Unknown Lever", action_type="totally_unknown_lever_xyz",
                    linked_target_id="t1", status="planned", start_year=2025, end_year=2030,
                    expected_impact=1.0, evidence=ev,
                )
            ],
        )
        assess_integrated(plan, pack)

        # 5. HITL review override hook
        fake_after = SimpleNamespace(
            state="second_done",
            effective={
                "decision": "correct",
                "reason_code": "wrong_value",
                "corrected_value": {"value": True},
                "correction_citation": {"doc_id": "d1", "page": 88},
            },
        )
        _emit_hitl_override_signal(
            "run-hooks", "CO1|Ind_A_icp|2025", fake_after, "second",
            {"company_id": "CO1", "field_definition": {"field_id": "Ind_A_icp"}, "value": {"value": False}},
        )

    emitted_types = {(s.stage, s.signal_type) for s in captured}
    expected_types = {
        ("ingestion", "decorative_photo_skipped"),
        ("ingestion", "ocr_empty_page"),
        ("ingestion", "docling_fallback"),
        ("retrieval", "query_decomposed"),
        ("retrieval", "zero_evidence_field"),
        ("retrieval", "low_rerank_score"),
        ("check", "modality_block_triggered"),
        ("check", "climate_math_warn"),
        ("domain", "sector_fallback_used"),
        ("domain", "unweighted_region_fallback"),
        ("domain", "unmapped_action_lever"),
        ("review", "hitl_override"),
    }
    assert expected_types.issubset(emitted_types)


def test_promote_overrides_dedup_and_holdout_immutability(tmp_path: Path) -> None:
    """AC-SI-10, AC-SI-11, AC-SI-12: final-only promotion, dedup, immutable tune/holdout splits."""

    class _StubRunStore:
        def load_companies(self, _run_id: str) -> list[CompanyRef]:
            return [CompanyRef(company_id="BASF", name="BASF SE"), CompanyRef(company_id="HM", name="Heidelberg Materials")]

        def read_results(self, _run_id: str) -> list[dict]:
            return [
                {
                    "company_id": "BASF",
                    "issuer_key": "isin:DE000BASF111",
                    "fields": [
                        {"field_id": "Ind_A_ambition_3", "period_end": "2025-12-31", "value": False},
                        {"field_id": "Ind_A_icp", "period_end": "2025-12-31", "value": True},
                        {"field_id": "Ind_Pending", "period_end": "2025-12-31", "value": False},
                    ],
                },
                {
                    "company_id": "HM",
                    "issuer_key": "isin:DE0006047004",
                    "fields": [
                        {"field_id": "Ind_A_ambition_3", "period_end": "2025-12-31", "value": False},
                    ],
                },
            ]

    schema = DataPointSchema(
        schema_id="tp_test",
        name="Transition Plan Test",
        fields=[
            FieldDefinition(field_id="Ind_A_ambition_3", name="Ambition", description="d", data_type=FieldDataType.BOOLEAN, extraction_instructions="e"),
            FieldDefinition(field_id="Ind_A_icp", name="ICP", description="d", data_type=FieldDataType.BOOLEAN, extraction_instructions="e"),
            FieldDefinition(field_id="Ind_Pending", name="Pending", description="d", data_type=FieldDataType.BOOLEAN, extraction_instructions="e"),
        ],
    )

    decisions = [
        # Final 2-step confirmed correction on BASF Ind_A_ambition_3
        ReviewDecision(
            item_key=field_item_key("isin:DE000BASF111", "Ind_A_ambition_3", "2025-12-31"),
            decision=DecisionKind.CORRECT, reason_code=DecisionReason.WRONG_VALUE,
            reviewer="a1", user_id="u1", role="analyst", snapshot_id="snap-1",
            corrected_value={"value": "true"},
            correction_citation=Citation(doc_id="basf_2025", doc_type=DocType.ANNUAL_REPORT_10K, page=142, quote="Net zero by 2050", span_text="Net zero by 2050", grounded=True),
            step="first", second_required=True, second_reasons=["correction"],
        ),
        ReviewDecision(
            item_key=field_item_key("isin:DE000BASF111", "Ind_A_ambition_3", "2025-12-31"),
            decision=DecisionKind.CORRECT, reason_code=DecisionReason.WRONG_VALUE,
            reviewer="a2", user_id="u2", role="approver", snapshot_id="snap-1",
            corrected_value={"value": "true"},
            correction_citation=Citation(doc_id="basf_2025", doc_type=DocType.ANNUAL_REPORT_10K, page=142, quote="Net zero by 2050", span_text="Net zero by 2050", grounded=True),
            step="second", second_required=False,
        ),
        # Final single-step reject (not disclosed) on BASF Ind_A_icp
        ReviewDecision(
            item_key=field_item_key("isin:DE000BASF111", "Ind_A_icp", "2025-12-31"),
            decision=DecisionKind.REJECT, reason_code=DecisionReason.NOT_DISCLOSED,
            reviewer="a1", user_id="u1", role="analyst", snapshot_id="snap-2",
            step="first", second_required=False,
        ),
        # Non-final first review waiting for second -> MUST NOT be promoted
        ReviewDecision(
            item_key=field_item_key("isin:DE000BASF111", "Ind_Pending", "2025-12-31"),
            decision=DecisionKind.CORRECT, reason_code=DecisionReason.WRONG_VALUE,
            reviewer="a1", user_id="u1", role="analyst", snapshot_id="snap-3",
            corrected_value={"value": "true"},
            step="first", second_required=True, second_reasons=["correction"],
        ),
        # Final APPROVE -> skipped when include_approved=False
        ReviewDecision(
            item_key=field_item_key("isin:DE0006047004", "Ind_A_ambition_3", "2025-12-31"),
            decision=DecisionKind.APPROVE, reason_code=DecisionReason.CONFIRMED,
            reviewer="a1", user_id="u1", role="analyst", snapshot_id="snap-4",
            step="first", second_required=False,
        ),
    ]

    out_file = tmp_path / "promoted_golden.json"
    summary1 = promote_overrides(_StubRunStore(), "run-101", decisions, out_path=out_file, schema=schema)  # type: ignore[arg-type]
    assert summary1.added == 2
    assert summary1.updated == 0
    assert summary1.skipped_non_override == 1
    assert summary1.total_cases == 2

    ds1 = PromotedGoldenDataset.model_validate_json(out_file.read_text(encoding="utf-8"))
    by_key = {c.case_key: c for c in ds1.cases}
    assert "BASF|Ind_Pending|2025-12-31" not in by_key
    assert by_key["BASF|Ind_A_ambition_3|2025-12-31"].expected_value is True
    assert by_key["BASF|Ind_A_ambition_3|2025-12-31"].citation is not None
    assert by_key["BASF|Ind_A_ambition_3|2025-12-31"].citation.page == 142
    assert by_key["BASF|Ind_A_icp|2025-12-31"].value_state == ValueState.NOT_FOUND

    # Lock an existing case as 'holdout' and re-promote with holdout_ratio=0.0 -> split MUST stay 'holdout'
    raw = json.loads(out_file.read_text(encoding="utf-8"))
    raw["cases"][0]["split"] = "holdout"
    locked_key = raw["cases"][0]["case_key"]
    out_file.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    summary2 = promote_overrides(
        _StubRunStore(), "run-102", decisions, out_path=out_file, schema=schema, holdout_ratio=0.0,  # type: ignore[arg-type]
    )
    assert summary2.added == 0
    assert summary2.updated == 2
    ds2 = PromotedGoldenDataset.model_validate_json(out_file.read_text(encoding="utf-8"))
    reloaded = {c.case_key: c for c in ds2.cases}
    assert reloaded[locked_key].split == "holdout"

    # Deterministic 70/30 distribution check across 100 synthetic keys
    splits = [deterministic_split(f"CO{i}", "Ind_A_1", "2025", holdout_ratio=0.30) for i in range(100)]
    holdouts = sum(1 for s in splits if s == "holdout")
    assert 15 <= holdouts <= 45


def test_postgres_signal_store_roundtrip_and_cli_diagnose_runs(tmp_path: Path) -> None:
    """AC-SI-5, AC-SI-6, AC-SI-7, AC-SI-9: Postgres JsonDocumentRepo persistence, wire(), and `arp diagnose-runs`."""
    dsn = _test_dsn()
    if not dsn:
        pytest.skip("ARP_POSTGRES_DSN not set")

    wire()
    assert isinstance(get_signal_sink(), PostgresSignalStore)

    run_a = f"test_si_run_{uuid.uuid4().hex[:8]}"
    run_b = f"test_si_run_{uuid.uuid4().hex[:8]}"
    store = PostgresSignalStore(dsn)
    repo = JsonDocumentRepo(dsn, SIGNAL_NAMESPACE)
    try:
        for co in ("BASF", "HM", "HOLCIM"):
            store.record(
                PipelineSignal(
                    stage="retrieval", signal_type="low_rerank_score", severity="warn",
                    run_id=run_a, company_id=co, field_key="Ind_A_production_39",
                )
            )
        store.record(
            PipelineSignal(
                stage="ingestion", signal_type="ocr_empty_page", severity="warn",
                run_id=run_b, company_id="ENEL", document_id="enel.pdf", page=9,
            )
        )

        run_a_signals = store.list_signals(run_id=run_a)
        assert len(run_a_signals) == 3
        assert {s.company_id for s in run_a_signals} == {"BASF", "HM", "HOLCIM"}

        # End-to-end CLI invocation (`arp diagnose-runs --run-id ... --format json --out ...`)
        out_json = tmp_path / "diag.json"
        runner = CliRunner()
        result = runner.invoke(
            cli_app,
            ["diagnose-runs", "--run-id", run_a, "--format", "json", "--out", str(out_json)],
        )
        assert result.exit_code == 0, result.output
        payload = json.loads(out_json.read_text(encoding="utf-8"))
        assert payload["total_signals"] == 3
        assert payload["clusters"][0]["signal_type"] == "low_rerank_score"
        assert payload["clusters"][0]["systemic"] is True
    finally:
        repo.delete(run_a)
        repo.delete(run_b)
