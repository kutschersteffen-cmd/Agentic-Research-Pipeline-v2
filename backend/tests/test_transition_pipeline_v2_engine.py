"""Comprehensive unit, property, and API tests for PR 4 (Transition Intel Multi-Topic Engine,
4-Pillar Barrier Governance, Barrier Overlay Cap, Argus Bridge, CSV full export, and Multi-Topic Packs).

Covers AC-18a..AC-21c, AC-29b, AC-30a..AC-31b, AC-38b, AC-40a..AC-41.
"""

from __future__ import annotations

import ast
import csv
import io
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session

from arp.api.auth import Principal, current_user
from arp.api.deps import get_flow_store
from arp.api.main import app
from arp.argus.flows import FlowStore, SchemaChoice
from arp.config import get_settings
from arp.db import models as m
from arp.db.engine import get_engine
from arp.domains.transition import public as transition
from arp.domains.transition.engine.barrier_engine import evaluate_barrier_cell, evaluate_barrier_matrix
from arp.domains.transition.engine.feasibility import assess_integrated, compare_assumptions_to_barriers
from arp.domains.transition.engine.models import (
    ActionLever,
    AssessmentPlan,
    BarrierCellResult,
    BarrierFactValue,
    BarrierOverlayCapConfig,
    BarrierPillar,
    ConfidenceTier,
    Controllability,
    DependencyAssumption,
    EntityProfile,
    EvidenceRef,
    ExternalCreditOrOffset,
    GovernanceProfile,
    HistoricalProgress,
    LegacyExposure,
    QuantifiedTarget,
    ResourceAllocation,
    ScoringConfig,
)
from arp.domains.transition.engine.packs import load_default_registry
from arp.domains.transition.engine.plan_engine import assess_plan
from arp.domains.transition.engine.scoring import compute_overall_score
from arp.schemas.common import CompanyRef, SourceDocument

REPO_ROOT = Path(__file__).resolve().parents[2]
_EV = EvidenceRef(document_id="doc_1", page_number=10, verbatim_quote="Verified disclosure.", confidence=0.95)


def _sample_plan(
    *,
    sector: str = "power_and_utilities",
    regions: list[str] | None = None,
    has_near_term: bool = True,
    board_approved: bool = True,
    rem_pct: float = 10.0,
    locked_in: list[LegacyExposure] | None = None,
    credits: list[ExternalCreditOrOffset] | None = None,
    deps: list[DependencyAssumption] | None = None,
    levers: list[ActionLever] | None = None,
) -> AssessmentPlan:
    targets = []
    if has_near_term:
        targets.append(
            QuantifiedTarget(
                target_id="T1",
                scope="scope_1_and_2",
                base_year=2020,
                target_year=2030,
                improvement_pct=50.0,
                third_party_validated=True,
                evidence=_EV,
            )
        )
    targets.append(
        QuantifiedTarget(
            target_id="T2",
            scope="scope_3",
            base_year=2020,
            target_year=2035,
            improvement_pct=30.0,
            third_party_validated=True,
            evidence=_EV,
        )
    )
    default_levers = levers if levers is not None else [
        ActionLever(
            lever_id="L1",
            name="Renewable Buildout",
            action_type="pwr.renewables",
            linked_target_id="T1",
            status="implemented",
            expected_impact=500_000.0,
            start_year=2024,
            end_year=2030,
            regions=regions or ["European Union"],
            evidence=_EV,
        )
    ]
    return AssessmentPlan(
        topic_id="climate_transition",
        entity=EntityProfile(
            entity_id="ent_test",
            name="Test Energy AG",
            sector=sector,
            reporting_year=2025,
            consolidation_boundary="Operational control",
            operating_regions=regions or ["European Union"],
            baseline_metrics={"scope_1_and_2": 1_000_000.0},
        ),
        targets=targets,
        levers=default_levers,
        resources=[
            ResourceAllocation(
                allocation_id="R1",
                linked_lever_id="L1",
                spend_type="CapEx",
                amount=500.0,
                currency="EUR",
                period_start=2025,
                period_end=2030,
                taxonomy_aligned=True,
                is_misaligned=False,
                evidence=_EV,
            )
        ],
        legacy_exposures=locked_in or [],
        governance=GovernanceProfile(
            board_oversight=True,
            plan_approved_by_board=board_approved,
            exec_remuneration_linked_pct=rem_pct,
            evidence=_EV,
        ),
        dependencies=deps or [],
        historical_progress=[
            HistoricalProgress(year=2024, actual_primary_metric=850_000.0, evidence=_EV),
        ],
        external_credits=credits or [],
    )


def _cells_with_l_count(n_low: int) -> list[BarrierCellResult]:
    pack = load_default_registry().get("climate_transition")
    cells = evaluate_barrier_matrix(pack)
    pwr_eu = [c for c in cells if c.sector == "power_and_utilities" and c.region == "European Union"]
    updated = []
    lows_set = 0
    for c in cells:
        if c in pwr_eu:
            if lows_set < n_low:
                updated.append(c.model_copy(update={"rating": "L"}))
                lows_set += 1
            else:
                updated.append(c.model_copy(update={"rating": "H"}))
        else:
            updated.append(c)
    return updated


# --- AC-18a..AC-18d: Barrier Overlay Cap & Hypothesis Invariant ---


def test_ac18a_moderate_barrier_cap() -> None:
    levers = [
        ActionLever(
            lever_id="L1",
            name="EU Solar",
            action_type="pwr.renewables",
            linked_target_id="T1",
            status="implemented",
            expected_impact=700_000.0,
            start_year=2024,
            end_year=2030,
            regions=["European Union"],
            evidence=_EV,
        ),
        ActionLever(
            lever_id="L2",
            name="US Storage",
            action_type="pwr.storage",
            linked_target_id="T1",
            status="implemented",
            expected_impact=300_000.0,
            start_year=2024,
            end_year=2030,
            regions=["United States"],
            evidence=_EV,
        ),
    ]
    plan = _sample_plan(regions=["European Union", "United States"], levers=levers)
    pack = load_default_registry().get("climate_transition")
    base_cells = evaluate_barrier_matrix(pack)
    cells = [
        c.model_copy(
            update={"rating": "L" if (c.indicator_code == "PWR-T1" and c.region == "United States") else "H"}
        )
        for c in base_cells
    ]
    cfg = ScoringConfig(barrier_overlay_cap=BarrierOverlayCapConfig(enabled=True, moderate_cap=70.0, severe_cap=55.0))
    res = transition.evaluate_company(
        "climate_transition",
        "ent_test",
        plan_override=plan,
        cells_override=cells,
        config_override=cfg,
        raw_score_override=74.5,
    )
    ov = res["overall_score"]
    assert ov["post_penalty_score"] == 74.5
    assert ov["l_barrier_count"] == 1
    assert ov["barrier_cap"] == 70.0
    assert ov["final_score"] == 70.0
    assert ov["capped_by_barriers"] is True
    assert ov["letter_rating"] == "AA"
    assert ov["stewardiq_grade"] == "B"


def test_ac18b_and_ac18d_severe_barrier_cap_and_disabled() -> None:
    plan = _sample_plan()
    cells = _cells_with_l_count(4)
    cfg_on = ScoringConfig(barrier_overlay_cap=BarrierOverlayCapConfig(enabled=True, severe_cap=55.0, moderate_cap=70.0))
    res_on = transition.evaluate_company(
        "climate_transition",
        "ent_test",
        plan_override=plan,
        cells_override=cells,
        config_override=cfg_on,
        raw_score_override=63.3,
    )
    ov_on = res_on["overall_score"]
    assert ov_on["barrier_cap"] == 55.0
    assert ov_on["final_score"] == 55.0
    assert ov_on["capped_by_barriers"] is True
    assert ov_on["letter_rating"] == "A"
    assert ov_on["stewardiq_grade"] == "B"

    # AC-18d: disabled cap
    cfg_off = ScoringConfig(barrier_overlay_cap=BarrierOverlayCapConfig(enabled=False, severe_cap=55.0))
    res_off = transition.evaluate_company(
        "climate_transition",
        "ent_test",
        plan_override=plan,
        cells_override=cells,
        config_override=cfg_off,
        raw_score_override=63.3,
    )
    ov_off = res_off["overall_score"]
    assert ov_off["barrier_cap"] is None
    assert ov_off["capped_by_barriers"] is False
    assert ov_off["final_score"] == 63.3


@given(
    raw_score=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    n_low=st.integers(min_value=0, max_value=4),
    severe_cap=st.floats(min_value=20.0, max_value=65.0, allow_nan=False, allow_infinity=False),
    moderate_cap=st.floats(min_value=65.0, max_value=90.0, allow_nan=False, allow_infinity=False),
    extra_crit=st.integers(min_value=0, max_value=3),
    extra_warn=st.integers(min_value=0, max_value=5),
)
@settings(max_examples=100, deadline=None, derandomize=True)
def test_ac18c_hypothesis_cap_invariants(
    raw_score: float,
    n_low: int,
    severe_cap: float,
    moderate_cap: float,
    extra_crit: int,
    extra_warn: int,
) -> None:
    pack = load_default_registry().get("climate_transition")
    plan = _sample_plan()
    cells = _cells_with_l_count(n_low)
    integrated = assess_integrated(plan, pack, barrier_cells=cells)
    cfg = ScoringConfig(
        barrier_overlay_cap=BarrierOverlayCapConfig(
            enabled=True,
            severe_cap=round(severe_cap, 1),
            moderate_cap=round(moderate_cap, 1),
            low_cap=100.0,
        )
    )
    ov = compute_overall_score(
        integrated,
        cfg,
        raw_score_override=round(raw_score, 1),
        extra_critical_count=extra_crit,
        extra_warning_count=extra_warn,
    )
    assert ov.barrier_cap is not None
    assert ov.final_score <= ov.raw_score
    assert ov.final_score <= ov.barrier_cap


# --- AC-40a..AC-40g: Pure Engine Rules, Gates, Staleness, Assumption Gap, Tool Schemas ---


def test_ac40a_to_ac40g_engine_rules() -> None:
    pack = load_default_registry().get("climate_transition")

    # AC-40a: CON_LOCKIN_01 CRITICAL
    lock_plan = _sample_plan(
        locked_in=[
            LegacyExposure(
                exposure_id="LE1",
                asset_type="Coal plant",
                remaining_lifetime_years=5,
                projected_locked_in_impact=9_000_000.0,
                phase_out_plan_disclosed=False,
                evidence=_EV,
            )
        ]
    )
    lock_res = assess_plan(lock_plan, pack)
    assert any(f.rule_id == "CON_LOCKIN_01" and f.severity == "CRITICAL" for f in lock_res.findings)

    # AC-40b: CON_CREDIT_01 CRITICAL
    credit_plan = _sample_plan(
        credits=[
            ExternalCreditOrOffset(
                credit_id="C1",
                credit_type="offset",
                volume=100_000.0,
                used_for_gross_target=True,
                evidence=_EV,
            )
        ]
    )
    credit_res = assess_plan(credit_plan, pack)
    assert any(f.rule_id == "CON_CREDIT_01" and f.severity == "CRITICAL" for f in credit_res.findings)

    # AC-40c: GATE_01 caps maturity_tier to Basic when no gross near-term primary target
    no_nt_plan = _sample_plan(has_near_term=False)
    no_nt_res = assess_plan(no_nt_plan, pack)
    assert no_nt_res.raw_score >= 45.0
    assert any(f.rule_id == "GATE_01" and f.severity == "CRITICAL" for f in no_nt_res.findings)
    assert no_nt_res.maturity_tier == "Basic"
    assert no_nt_res.capped_by_gating is True

    # AC-40d: GOV_01 caps maturity_tier to Intermediate when plan_approved_by_board=False
    gov_plan = _sample_plan(board_approved=False)
    gov_res = assess_plan(gov_plan, pack)
    assert gov_res.raw_score >= 75.0
    assert any(f.rule_id == "GOV_01" and f.severity == "WARNING" for f in gov_res.findings)
    assert gov_res.maturity_tier == "Intermediate"
    assert gov_res.capped_by_gating is True

    # AC-40e: Staleness independent of confidence (549 days > 548)
    as_of = date(2026, 12, 12)
    spec = next(ind for ind in pack.barrier_indicators if ind.code == "PWR-R1")
    stale_fact = BarrierFactValue(
        id="f_stale",
        indicator_code="PWR-R1",
        region="European Union",
        fact_id="carbon_price",
        value=80.0,
        unit="USD/tCO2",
        document="EU ETS",
        quote="ETS price 80",
        confidence=ConfidenceTier.HIGH,
        verified_at=as_of - timedelta(days=549),
    )
    cell = evaluate_barrier_cell(spec, "European Union", [stale_fact], as_of=as_of, staleness_days=548)
    assert cell.is_stale is True
    assert cell.confidence == ConfidenceTier.HIGH

    # AC-40f: Assumption-vs-Reality Gap (±15% tolerance)
    dep_plan = _sample_plan(
        deps=[
            DependencyAssumption(
                dependency_id="D1",
                pillar=BarrierPillar.REGULATION,
                description="Assumed EU ETS carbon price",
                controllability=Controllability.LOW,
                metric_key="carbon_price",
                assumed_value=120.0,
                unit="USD/tCO2",
                region="European Union",
                evidence=_EV,
            )
        ]
    )
    verified_fact = stale_fact.model_copy(update={"value": 68.0, "verified_at": as_of})
    verified_cell = evaluate_barrier_cell(spec, "European Union", [verified_fact], as_of=as_of)
    gaps = compare_assumptions_to_barriers(dep_plan, pack, {("PWR-R1", "European Union"): verified_cell})
    assert len(gaps) == 1
    assert gaps[0].assessment == "optimistic_gap"
    assert gaps[0].gap_value == 52.0

    # AC-40g: build_topic_tool_schemas metric enum == exact 8 semantic_registry keys
    schemas = transition.build_topic_tool_schemas("climate_transition")
    get_metric = next(s for s in schemas if s["name"] == "get_metric_definition")
    assert set(get_metric["parameters"]["properties"]["metric_key"]["enum"]) == set(pack.semantic_registry.keys())
    assert len(get_metric["parameters"]["properties"]["metric_key"]["enum"]) == 8


# --- AC-38b: Topic Pack Synonyms & Retrieval ---


def test_ac38b_topic_synonyms_and_retrieval(pg_env: str) -> None:
    from arp.config import Settings
    from arp.retrieval.evidence import EvidenceRequest, find_evidence
    from arp.retrieval.index import index_documents

    syns = transition.topic_synonyms("climate_transition")
    assert "green CapEx" in syns
    assert "EU Taxonomy-aligned capital expenditure" in syns["green CapEx"]

    text = (
        "# Taxonomy\n"
        "Our EU Taxonomy-aligned capital expenditure reached EUR 600 million in FY2025.\n\n"
        "# Corporate\n"
        "General corporate administrative expenses and office leases.\n"
    )
    doc = SourceDocument(
        doc_id="doc_ac38b",
        company_id="c_ac38b",
        doc_type="transition_plan",
        title="AR25",
        full_text=text,
        page_breaks=[0],
    )
    st_cfg = Settings(postgres_dsn=pg_env, evidence_profile="fulltext")
    index_documents([doc], st_cfg, embed=False)
    res = find_evidence(
        EvidenceRequest(
            company_id="c_ac38b",
            query="green CapEx",
            synonyms=syns,
            top_k=2,
            profile="fulltext",
        ),
        st_cfg,
    )
    assert res.passages
    assert "EU Taxonomy-aligned capital expenditure" in res.passages[0].text


# --- AC-29b & AC-41: Static Architecture & Exclusion Checks ---


def test_ac29b_and_ac41_architecture_and_exclusions() -> None:
    # AC-29b: arp/argus and arp/domains/argus never import arp.domains.transition
    for rel in ("backend/arp/argus", "backend/arp/domains/argus"):
        for py in (REPO_ROOT / rel).rglob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("arp.domains.transition"), f"Forbidden import in {py}"
                elif isinstance(node, ast.ImportFrom) and node.module:
                    assert not node.module.startswith("arp.domains.transition"), f"Forbidden import in {py}"

    # AC-41: zero WorkbenchView.tsx or WorkspaceStore
    assert list(REPO_ROOT.rglob("WorkbenchView.tsx")) == []
    for src in (REPO_ROOT / "frontend" / "src").rglob("*.ts*"):
        assert "class WorkspaceStore" not in src.read_text(encoding="utf-8")


# --- Postgres + FastAPI Integration Tests (AC-19a, AC-19b, AC-20a..AC-21c, AC-30a..AC-31b) ---


def _api_client(pg: str, monkeypatch, user: Principal) -> TestClient:
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    get_settings.cache_clear()
    app.dependency_overrides[current_user] = lambda: user
    return TestClient(app)


@pytest.fixture()
def pg_env(pg, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    get_settings.cache_clear()
    yield pg
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_ac19a_argus_to_assessment_plan_hydrates_levers_and_regions(pg_env: str) -> None:
    from arp.db.fields import SchemaRegistry
    from arp.domains.argus.public import PRESETS

    SchemaRegistry(pg_env).save(PRESETS["sch_transition_plan_actions"]())
    isin = f"DE{uuid.uuid4().hex[:10].upper()}"
    ref = f"isin_{isin}"
    with Session(get_engine(pg_env)) as s, s.begin():
        comp = m.Company(name="Hydrate AG", isic_code="3510", country="DE")
        s.add(comp)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=comp.id, scheme=m.IdScheme.ISIN, value=isin))
        rows = [
            ("ta_action_text", "action:doc1:12:1", {"value": "Utility-scale solar buildout"}),
            ("ta_action_id", "action:doc1:12:1", {"value": "pwr.renewables"}),
            ("ta_action_status", "action:doc1:12:1", {"value": "implemented"}),
            ("ta_action_region", "action:doc1:12:1", {"value": "European Union"}),
            ("ta_action_text", "action:doc1:13:2", {"value": "Grid-scale battery storage"}),
            ("ta_action_id", "action:doc1:13:2", {"value": "pwr.storage"}),
            ("ta_action_status", "action:doc1:13:2", {"value": "planned"}),
            ("ta_action_region", "action:doc1:13:2", {"value": "United States"}),
            ("ta_operates_eu", "", {"value": True}),
            ("ta_operates_us", "", {"value": True}),
            ("ta_operates_cn", "", {"value": False}),
        ]
        for fid, basis, val in rows:
            obs = m.FieldObservation(
                company_id=comp.id,
                field_id=fid,
                field_version=1,
                source_kind=m.SourceKind.EXTRACTION,
                value=val,
                value_state="found",
                confidence=0.95,
            )
            s.add(obs)
            s.flush()
            s.add(
                m.CompanyFact(
                    company_id=comp.id,
                    field_id=fid,
                    period_end=date(2025, 12, 31),
                    basis=basis,
                    value=val,
                    status=m.FactStatus.APPROVED,
                    observation_id=obs.id,
                )
            )

    plan = transition.argus_to_assessment_plan("climate_transition", ref)
    assert len(plan.levers) == 2
    assert plan.entity.operating_regions == ["European Union", "United States"]


def test_ac19b_ac20_ac21_ac30_ac31_api_contracts(pg_env: str, monkeypatch, tmp_path: Path) -> None:
    analyst = Principal(user_id="analyst_1", name="Analyst One", role="analyst")
    approver = Principal(user_id="approver_1", name="Approver One", role="approver")
    client = _api_client(pg_env, monkeypatch, analyst)

    # AC-30a: nature_tnfd project -> 4 indicators (NAT-*), 7 semantic metrics, GET .../indicators == []
    r = client.post("/api/transition-projects", json={"name": "Nature Pilot", "theme": "nature_tnfd"})
    assert r.status_code == 201
    nat_pid = r.json()["project_id"]
    nat_mat = client.get(f"/api/transition-projects/{nat_pid}/barriers/four-pillar-matrix")
    assert nat_mat.status_code == 200
    assert [i["code"] for i in nat_mat.json()["indicators"]] == ["NAT-R1", "NAT-T1", "NAT-D1", "NAT-E1"]
    nat_pack = client.get(f"/api/transition-projects/{nat_pid}/topic-pack")
    assert nat_pack.status_code == 200
    assert len(nat_pack.json()["semantic_registry"]) == 7
    assert nat_pack.json()["agent_tool_schemas"]
    assert client.get(f"/api/transition-projects/{nat_pid}/indicators").json() == []

    # AC-30b: critical_minerals project -> 4 indicators (MIN-*), 6 semantic metrics
    r = client.post("/api/transition-projects", json={"name": "Minerals Pilot", "theme": "critical_minerals"})
    assert r.status_code == 201
    min_pid = r.json()["project_id"]
    min_mat = client.get(f"/api/transition-projects/{min_pid}/barriers/four-pillar-matrix")
    assert [i["code"] for i in min_mat.json()["indicators"]] == ["MIN-R1", "MIN-T1", "MIN-D1", "MIN-E1"]
    min_pack = client.get(f"/api/transition-projects/{min_pid}/topic-pack")
    assert len(min_pack.json()["semantic_registry"]) == 6

    # AC-19b: seed issuer via PUT .../inputs with 2 levers (EU, US) and inspect GET .../detail
    ref = f"isin_DE{uuid.uuid4().hex[:10].upper()}"
    put_r = client.put(
        f"/api/transition-projects/climate_transition/companies/{ref}/inputs",
        json={
            "company": "Rhein Power AG",
            "sector": "Power",
            "region": "EU",
            "indicators": {
                "tc_lowcarbon_capex_share_pct": 65.0,
                "A_ambition_1": True,
                "A_ambition_2": True,
            },
            "levers": [
                {"name": "EU Solar", "status": "implemented", "region": "EU", "promised_abatement_share": 60.0},
                {"name": "US Storage", "status": "planned", "region": "US", "promised_abatement_share": 40.0},
            ],
        },
    )
    assert put_r.status_code == 200
    detail = client.get(f"/api/transition-projects/climate_transition/companies/{ref}/detail")
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["lever_assessments"]) == 2
    for p in ("regulation", "technology", "demand", "economics"):
        assert isinstance(body["pillar_feasibility"][p], int | float)
    ov = body["overall_score"]
    for k in ("raw_score", "post_penalty_score", "barrier_cap", "final_score"):
        assert isinstance(ov[k], int | float)
    assert ov["conclusion_label"]

    # AC-20a..AC-20e: 4-pillar barrier governance via HTTP
    # 409 ratify with no open proposal (as approver)
    app.dependency_overrides[current_user] = lambda: approver
    assert client.post("/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/ratify", json={"accept": True}).status_code == 409
    # Propose as analyst
    app.dependency_overrides[current_user] = lambda: analyst
    p_res = client.post(
        "/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/propose",
        json={"proposed_rating": "M", "rationale": "Updated LCOE auction evidence"},
    )
    assert p_res.status_code == 200
    assert p_res.json()["status"] == "proposed"
    assert p_res.json()["proposed_rating"] == "M"
    # Non-approver ratify -> 403
    assert client.post("/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/ratify", json={"accept": True}).status_code == 403
    # Distinct approver reject -> 200 restores bundled
    app.dependency_overrides[current_user] = lambda: approver
    rej = client.post("/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/ratify", json={"accept": False})
    assert rej.status_code == 200
    assert rej.json()["status"] == "bundled"
    assert rej.json()["proposed_rating"] is None
    # Approver proposes -> same approver tries self-ratify -> 403
    client.post(
        "/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/propose",
        json={"proposed_rating": "L", "rationale": "Self-proposal check"},
    )
    assert client.post("/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/ratify", json={"accept": True}).status_code == 403
    # Distinct approver ratifies accept=True -> 200 ratified
    approver_2 = Principal(user_id="approver_2", name="Approver Two", role="approver")
    app.dependency_overrides[current_user] = lambda: approver_2
    rat = client.post("/api/transition-projects/climate_transition/barriers/PWR-E1/European Union/ratify", json={"accept": True})
    assert rat.status_code == 200
    assert rat.json()["status"] == "ratified"
    assert rat.json()["rating"] == "L"

    # AC-21c: Argus bridge router returns 422 for non-transition schema
    app.dependency_overrides[current_user] = lambda: analyst
    fstore = FlowStore(pg_env, tmp_path)
    app.dependency_overrides[get_flow_store] = lambda: fstore
    flow = fstore.create(analyst)

    def _set_green_flow(fl) -> None:
        fl.companies = [CompanyRef(company_id="c_green", name="Green Co", isin="DE0001234567")]
        fl.schema_choice = SchemaChoice(schema_id="sch_green_lowcarbon", version=1)
        fl.step = 5

    fstore.update(flow.flow_id, _set_green_flow)
    bad_bridge = client.post(
        f"/api/argus/flows/{flow.flow_id}/companies/c_green/apply-transition-assessment",
        json={"project_id": "climate_transition"},
    )
    assert bad_bridge.status_code == 422
    assert "sch_green_lowcarbon" in bad_bridge.json()["detail"]

    # Valid Argus bridge flow returns 200 with canonical_href
    t_flow = fstore.create(analyst)

    def _set_transition_flow(fl) -> None:
        fl.companies = [CompanyRef(company_id="rhein", name="Rhein Power AG", isin=ref.removeprefix("isin_"))]
        fl.schema_choice = SchemaChoice(schema_id="transition_plan_indicators", version=1)
        fl.step = 5

    fstore.update(t_flow.flow_id, _set_transition_flow)
    ok_bridge = client.post(
        f"/api/argus/flows/{t_flow.flow_id}/companies/rhein/apply-transition-assessment",
        json={"project_id": "climate_transition"},
    )
    assert ok_bridge.status_code == 200
    assert ok_bridge.json()["issuer_ref"] == ref
    assert ok_bridge.json()["canonical_href"] == f"#/transition/company/{ref}?from=argus:{t_flow.flow_id}"

    # AC-31a & AC-31b: export.csv standard unchanged vs ?detail=full appends 11 columns
    sc = client.post(
        "/api/transition-projects/climate_transition/scorecards",
        json={
            "name": "Standard Scale",
            "scorecard": {
                "groups": [
                    {
                        "id": "ambition",
                        "weight": 100,
                        "indicators": [{"id": "A_ambition_1", "weight": 1, "rule": {"type": "yes_no"}}],
                    }
                ],
                "rating_scale": "7_band",
            },
        },
    )
    assert sc.status_code == 201
    sc_id = sc.json()["scorecard_id"]
    app.dependency_overrides[current_user] = lambda: approver
    assert client.post(f"/api/transition-projects/climate_transition/scorecards/{sc_id}/versions/1/ratify").status_code == 200
    app.dependency_overrides[current_user] = lambda: analyst
    asm = client.post("/api/transition-projects/climate_transition/assessments")
    assert asm.status_code == 201
    asm_id = asm.json()["assessment_id"]

    std_csv = client.get(f"/api/transition-projects/climate_transition/assessments/{asm_id}/export.csv")
    assert std_csv.status_code == 200
    std_header = next(csv.reader(io.StringIO(std_csv.text)))
    assert std_header == [
        "rank",
        "issuer_ref",
        "company",
        "composite_score",
        "letter_rating",
        "ambition",
        "abatement_on_l_or_m_tech_pct",
        "coverage_pct",
        "override_status",
    ]

    full_csv = client.get(f"/api/transition-projects/climate_transition/assessments/{asm_id}/export.csv?detail=full")
    assert full_csv.status_code == 200
    full_rows = list(csv.reader(io.StringIO(full_csv.text)))
    assert full_rows[0] == [
        *std_header,
        "raw_score",
        "barrier_cap",
        "final_score",
        "capped_by_barriers",
        "feasibility_score",
        "binding_pillar",
        "conclusion_label",
        "walk_pct",
        "talk_pct",
        "math_critical_count",
        "math_warning_count",
    ]
    assert len(full_rows) >= 2
