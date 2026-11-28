"""Area 11 (Features 18, 19, 20, 24 / PRs F11 & F15): Shared Retrieval, Funnel Default/Tuning & Revenue Share."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from arp.config import Settings
from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.schemas.thematic import ActivityDefinition, AgentOpinion
from arp.storage.xbrl_store import XbrlStore
from tests.e2e_roadmap.helpers import (
    make_citation,
    make_revenue_resolver_ctx,
    make_segment_row,
    make_source_doc,
    release_taxonomy_schema,
    write_exposure_golden_set,
)

EVIDENCE_REF_KEYS = {"chunk_id", "doc_id", "rank", "page", "char_start", "char_end", "section", "scores", "ranks"}


def _electrolyser_activity() -> ActivityDefinition:
    return ActivityDefinition(
        activity_id="act_h2",
        name="Hydrogen Electrolysers",
        in_scope_description="Manufactures hydrogen electrolysers and stacks.",
        out_of_scope_description="Hydrogen peroxide chemicals.",
        seed_keywords=["hydrogen", "electrolyser"],
        exclusion_keywords=["hydrogen peroxide"],
    )


def _seed_xbrl_segments(xbrl_dir: Path, *, cik: str = "0000100001", company_id: str = "c_rev") -> XbrlStore:
    store = XbrlStore(xbrl_dir)
    store.set_meta(cik, source_sha="a" * 64, tags=None, company_id=company_id, company_name="RevCo", fact_count=3)
    rows = [
        make_segment_row(company_id, "Hydrogen Systems", 300.0),
        make_segment_row(company_id, "Industrial Gases", 500.0),
        make_segment_row(company_id, "Services", 200.0),
    ]
    store.write_segments(cik, rows)
    return store


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (8 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
async def test_t1_matcher_shared_retrieval_records_evidence_refs_and_grounds_adjudicator(fake_llm):
    """match_company_activity routes via field_evidence, populates EvidenceRef[], and passes Evidence to adjudicator."""
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    body = "Intro text.\n\nOur battery electric vehicle division grew 45% in 2025.\n\nClosing remarks."
    doc = make_source_doc("d1", "c1", body, page_breaks=[0, 14, 68])
    act = ActivityDefinition(
        activity_id="a_ev",
        name="Battery Electric Vehicles",
        in_scope_description="Makes battery electric vehicles.",
        out_of_scope_description="Oil refining.",
        seed_keywords=["battery electric"],
    )
    quote = "Our battery electric vehicle division grew 45% in 2025."
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote=quote)],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.92,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote=quote)],
                )
            ],
        }
    )
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False)
    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="EV Co"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=settings,
    )

    assert match.evidence_status == "selected"
    assert len(match.evidence) >= 1
    ev0 = match.evidence[0].model_dump(mode="json")
    assert set(ev0.keys()) == EVIDENCE_REF_KEYS
    assert ev0["rank"] == 1
    assert ev0["doc_id"] == "d1"
    assert "Evidence:" in llm.prompts[-1] and "Advocate opinion:" in llm.prompts[-1]
    assert llm.prompts[-1].index("Evidence:") < llm.prompts[-1].index("Advocate opinion:")
    assert match.citations[0].grounded is True
    assert match.flagged_for_review is False


@pytest.mark.tier1
async def test_t1_matcher_shared_retrieval_german_expansion_selects_okostrom(fake_llm):
    """Shared field_evidence German keyword expansion surfaces 'Ökostrom' for seed_keywords=['renewable']."""
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    text = "Wir verkaufen Ökostrom an Haushalte und Gewerbe."
    doc = make_source_doc("d_de", "c_de", text)
    act = ActivityDefinition(
        activity_id="a_ren",
        name="Renewable Power",
        in_scope_description="Sells renewable electricity.",
        out_of_scope_description="Coal.",
        seed_keywords=["renewable"],
    )
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d_de", quote=text)],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.9,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d_de", quote=text)],
                )
            ],
        }
    )
    match, _ = await match_company_activity(
        CompanyRef(company_id="c_de", name="DE Utility"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False),
    )
    assert match.evidence_status == "selected"
    assert match.verdict == "include"


@pytest.mark.tier1
def test_t1_funnel_default_setting_is_none_and_tuned_only_strips_tuned_meta(tmp_path):
    """Settings.models_universe_funnel_enabled defaults to None; thresholds_for(..., tuned_only=True) strips 'tuned'."""
    from arp.research.funnel_thresholds import thresholds_for

    assert Settings().models_universe_funnel_enabled is None
    tf = tmp_path / "thresholds.json"
    tf.write_text(
        json.dumps(
            {
                "default": {"k1": 25, "k2": 6, "t_rerank": 1.5, "t_entail": 0.5},
                "theme_tuned": {
                    "k1": 25,
                    "k2": 6,
                    "t_rerank": 2.0,
                    "t_entail": 0.7,
                    "tuned": {"set_id": "s1", "holdout_recall": 0.96},
                },
                "theme_hand": {"k1": 25, "k2": 6, "t_rerank": 1.0, "t_entail": 0.5},
            }
        ),
        encoding="utf-8",
    )
    tuned = thresholds_for("theme_tuned", path=tf, tuned_only=True)
    assert tuned == {"k1": 25, "k2": 6, "t_rerank": 2.0, "t_entail": 0.7}
    assert "tuned" not in tuned
    assert thresholds_for("theme_hand", path=tf, tuned_only=True) is None


@pytest.mark.tier1
async def test_t1_revenue_share_reported_short_circuits_debate_and_enters_l1(isolated_env, fake_llm):
    """Reported XBRL segment revenue resolves to source='reported', skips LLM debate, and enters L1 layer."""
    from arp.research.exposure_layers import run_company_l1
    from arp.research.match_graph import match_company_activity
    from arp.research.revenue_exposure.resolver import resolve_company_activity_exposure

    xstore = _seed_xbrl_segments(isolated_env["xbrl_dir"])
    act = _electrolyser_activity()
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    company = CompanyRef(company_id="c_rev", name="RevCo")
    rev, _ = await resolve_company_activity_exposure(company, act, None, documents=[], ctx=ctx, llm=fake_llm({}))
    assert rev.revenue.source == "reported"
    assert rev.revenue.value_pct == pytest.approx(0.3)
    assert rev.revenue.low_pct is None and rev.revenue.high_pct is None
    assert "Reported segments (FY2025): Hydrogen Systems" in (rev.revenue.notes or "")

    llm = fake_llm({})
    match, _ = await match_company_activity(
        company,
        act,
        documents=[],
        documents_by_id={},
        llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False),
        revenue_resolver=ctx,
    )
    assert llm.calls == []
    assert match.verdict == "include"
    assert "Resolved via reported segment revenue: 30.0%" in (match.adjudicator_rationale or "")
    assert match.evidence_status is None
    l1_rows = run_company_l1([company], [{"company_id": company.company_id, "company_matches": [match.model_dump(mode="json")]}])
    assert l1_rows[0][2] == pytest.approx(0.3)


@pytest.mark.tier1
async def test_t1_revenue_share_modelled_from_segment_note_runs_debate_and_excluded_from_l1(isolated_env, fake_llm):
    """Modelled segment-note range sets low_pct/high_pct, runs debate with arbitration weight 0.4, excluded from L1."""
    from arp.research.exposure_layers import run_company_l1
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000100002", source_sha="b" * 64, tags=None, company_id="c_mod", company_name="ModCo", fact_count=2)
    xstore.write_segments(
        "0000100002",
        [
            make_segment_row("c_mod", "Gas Systems", 400.0),
            make_segment_row("c_mod", "Other", 600.0),
        ],
    )
    (xstore.company_dir("0000100002") / "segment_note.txt").write_text(
        "Our Gas Systems segment designs and sells hydrogen electrolyser stacks for industrial clients.",
        encoding="utf-8",
    )
    act = _electrolyser_activity()
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    doc = make_source_doc("d1", "c_mod", "ModCo Gas Systems produces hydrogen electrolyser stacks.")
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="hydrogen electrolyser stacks")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.88,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="hydrogen electrolyser stacks")],
                )
            ],
        }
    )
    company = CompanyRef(company_id="c_mod", name="ModCo")
    match, _ = await match_company_activity(
        company,
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False),
        revenue_resolver=ctx,
    )
    assert len(llm.calls) == 3
    assert match.revenue_exposure is not None
    assert match.revenue_exposure.revenue.source == "modelled"
    assert match.revenue_exposure.revenue.low_pct == pytest.approx(0.12)
    assert match.revenue_exposure.revenue.high_pct == pytest.approx(0.20)
    assert match.revenue_exposure.revenue.value_pct == pytest.approx(0.16)
    l1_rows = run_company_l1([company], [{"company_id": company.company_id, "company_matches": [match.model_dump(mode="json")]}])
    assert l1_rows[0][2] is None


@pytest.mark.tier1
def test_t1_revenue_share_post_themes_runs_enables_revenue_exposure_without_catalogue(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal
):
    """POST /api/themes/runs with ARP_THEME_REVENUE_SHARE_ENABLED=true sets revenue_exposure_enabled=True with no catalogue."""
    from arp.config import get_settings
    from arp.schemas.taxonomy import DerivationMethod
    from arp.schemas.thematic import ThemeDefinition
    from arp.storage.taxonomy_store import TaxonomyStore

    ensure_schema(isolated_pg_db)
    tstore = TaxonomyStore(isolated_env["taxonomies_dir"], dsn=isolated_pg_db)
    tax = tstore.create(
        "H2 Theme",
        ThemeDefinition(theme_id="t_h2", name="H2", description="H2", activities=[_electrolyser_activity()]),
        DerivationMethod.MANUAL,
    )
    ratified = tstore.ratify(tax.taxonomy_id, tax.version, ratified_by="ada")
    release_taxonomy_schema(isolated_pg_db, ratified)

    monkeypatch.setenv("ARP_THEME_REVENUE_SHARE_ENABLED", "true")
    get_settings.cache_clear()
    set_principal("analyst", "alice", "Alice")
    # Schedule with mocked background runner so no real LLM executes
    from arp.api.routers import themes as themes_router

    monkeypatch.setattr(themes_router, "schedule_llm_run", lambda **kw: kw["create_fn"]())
    r = api_client.post(
        "/api/themes/runs",
        json={"taxonomy_id": tax.taxonomy_id, "companies": [{"company_id": "c1", "name": "C1"}]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["revenue_exposure_enabled"] is True


@pytest.mark.tier1
def test_t1_funnel_tune_cli_writes_thresholds_atomically_on_pass_with_zero_llm(
    isolated_pg_db, isolated_env, standins_dir, monkeypatch, run_cli
):
    """`arp golden-set funnel-tune` makes 0 LLM calls and atomically updates thresholds JSON on holdout pass."""
    from arp import models as arp_models

    ensure_schema(isolated_pg_db)
    set_dir = isolated_env["runs_dir"].parent / "ft_set"
    docs_dir = isolated_env["documents_dir"] / "ft_docs"
    write_exposure_golden_set(
        set_dir.parent,
        set_dir.name,
        cases=[
            {"case_id": "t1", "company": "Pos1", "split": "tune", "label": "core"},
            {"case_id": "t2", "company": "Neg1", "split": "tune", "label": "not"},
            {"case_id": "h1", "company": "HPos", "split": "holdout", "label": "core"},
            {"case_id": "h2", "company": "HNeg", "split": "holdout", "label": "not"},
        ],
        kind="activity",
        subject="Makes solar panels",
    )
    (set_dir / "taxonomies" / "tax_ft_set").mkdir(parents=True, exist_ok=True)
    tax = {
        "taxonomy_id": "tax_ft_set",
        "name": "FT",
        "version": 1,
        "status": "draft",
        "derivation_method": "manual",
        "created_at": "2026-11-01T00:00:00Z",
        "theme": {
            "theme_id": "theme_ft_set",
            "name": "FT",
            "description": "FT",
            "activities": [
                {
                    "activity_id": "a1",
                    "name": "Solar Panels",
                    "in_scope_description": "Makes solar panels.",
                    "out_of_scope_description": "Coal.",
                    "seed_keywords": ["solar"],
                    "core_sectors": [],
                }
            ],
        },
    }
    (set_dir / "taxonomies" / "tax_ft_set" / "v1.json").write_text(json.dumps(tax), encoding="utf-8")
    (set_dir / "taxonomies" / "tax_ft_set" / "latest.json").write_text('{"latest_version": 1}', encoding="utf-8")
    for cid, text in (("t1", "solar panels positive"), ("t2", "solar negative"), ("h1", "solar panels positive"), ("h2", "solar negative")):
        p = docs_dir / cid / "other"
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{cid}.txt").write_text(text, encoding="utf-8")

    thresholds_file = isolated_env["runs_dir"].parent / "funnel_thresholds.json"
    thresholds_file.write_text(json.dumps({"default": {"k1": 25, "k2": 6, "t_rerank": 1.0, "t_entail": 0.5}}), encoding="utf-8")
    monkeypatch.setenv("ARP_FUNNEL_THRESHOLDS_PATH", str(thresholds_file))
    prov = {"capability": "test", "source": "local"}
    monkeypatch.setattr(
        arp_models, "embed", lambda texts, **_kw: (np.tile(np.array([1.0, 0.0], dtype=np.float32), (len(texts), 1)), prov)
    )
    monkeypatch.setattr(
        arp_models, "rerank", lambda _q, texts, **_kw: ([3.0 if "positive" in t else 0.5 for t in texts], prov)
    )
    monkeypatch.setattr(
        arp_models,
        "classify",
        lambda texts, labels, **_kw: ([{lab: (0.9 if "positive" in t else 0.1) for lab in labels} for t in texts], prov),
    )

    res = run_cli("golden-set", "funnel-tune", "--set", str(set_dir), "--documents-dir", str(docs_dir), "--min-recall", "0.5")
    assert res.exit_code == 0, res.output
    assert "wrote theme_ft_set to" in res.output
    assert standins_dir.read_calls() == []
    updated = json.loads(thresholds_file.read_text(encoding="utf-8"))
    assert "default" in updated and "theme_ft_set" in updated
    assert "tuned" in updated["theme_ft_set"]


@pytest.mark.tier1
def test_t1_runs_results_endpoint_returns_evidence_refs_without_passage_text(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """GET /api/runs/{id}/results exposes exact 9-key evidence[] items and tolerates legacy rows."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(run_id="r_ev_api", run_type="theme", status=JobStatus.COMPLETED, created_at="2026-11-01T00:00:00Z", company_count=2)
    )
    store.save_companies("r_ev_api", [CompanyRef(company_id="c_new", name="New"), CompanyRef(company_id="c_old", name="Old")])
    store.append_result(
        "r_ev_api",
        {
            "company_id": "c_new",
            "name": "New",
            "company_matches": [
                {
                    "company_id": "c_new",
                    "name": "New",
                    "activity_id": "a1",
                    "activity_name": "A1",
                    "verdict": "include",
                    "exposure_estimate": "significant",
                    "confidence": 0.9,
                    "adjudicator_rationale": "Grounded evidence selected.",
                    "evidence_status": "selected",
                    "evidence": [
                        {
                            "chunk_id": "chk_1",
                            "doc_id": "d1",
                            "rank": 1,
                            "page": 2,
                            "char_start": 0,
                            "char_end": 120,
                            "section": "Overview",
                            "scores": {"bm25": 4.2},
                            "ranks": {"bm25": 1},
                        }
                    ],
                }
            ],
        },
    )
    store.append_result(
        "r_ev_api",
        {
            "company_id": "c_old",
            "name": "Old",
            "company_matches": [
                {
                    "company_id": "c_old",
                    "name": "Old",
                    "activity_id": "a1",
                    "activity_name": "A1",
                    "verdict": "include",
                    "exposure_estimate": "significant",
                    "confidence": 0.8,
                    "adjudicator_rationale": "Legacy match without evidence_status.",
                }
            ],
        },
    )
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/runs/r_ev_api/results")
    assert r.status_code == 200, r.text
    rows = {m["company_id"]: m for m in r.json()["matches"]}
    assert rows["c_new"]["evidence_status"] == "selected"
    assert set(rows["c_new"]["evidence"][0].keys()) == EVIDENCE_REF_KEYS
    assert rows["c_old"]["evidence_status"] is None
    assert rows["c_old"]["evidence"] == []


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (8 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
async def test_t2_matcher_no_documents_and_no_matching_chunks_set_exact_evidence_status(fake_llm):
    """documents=[] -> no_documents/uncertain; zero keyword hits -> no_matching_chunks/exclude; 0 LLM calls."""
    from arp.research.match_graph import match_company_activity

    act = _electrolyser_activity()
    llm = fake_llm({})
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False)

    m_nodocs, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[],
        documents_by_id={},
        llm=llm,
        settings=settings,
    )
    assert m_nodocs.verdict == "uncertain"
    assert m_nodocs.evidence_status == "no_documents"
    assert m_nodocs.evidence == []

    doc = make_source_doc("d1", "c1", "Completely unrelated timber and forestry report.")
    m_nohit, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=settings,
    )
    assert m_nohit.verdict == "exclude"
    assert m_nohit.confidence == 1.0
    assert m_nohit.evidence_status == "no_matching_chunks"
    assert m_nohit.evidence == []
    assert llm.calls == []


@pytest.mark.tier2
async def test_t2_matcher_ungrounded_adjudicator_citation_flags_review_while_advocate_only_does_not(fake_llm):
    """Adjudicator ungrounded quote sets flagged_for_review=True; advocate-only ungrounded quote does not (D5)."""
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    doc = make_source_doc("d1", "c1", "Our hydrogen electrolyser plant ships 200 MW per year.")
    act = _electrolyser_activity()
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False)

    llm_adj_bad = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="hydrogen electrolyser plant")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.95,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="FABRICATED QUOTE NOT IN EVIDENCE")],
                )
            ],
        }
    )
    m_bad, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm_adj_bad,
        settings=settings,
    )
    assert m_bad.citations[0].grounded is False
    assert m_bad.flagged_for_review is True

    llm_adv_bad = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="FABRICATED ADVOCATE QUOTE", grounded=True, page=99)],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.95,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="Our hydrogen electrolyser plant ships 200 MW per year.")],
                )
            ],
        }
    )
    m_ok, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm_adv_bad,
        settings=settings,
    )
    assert m_ok.advocate.citations[0].grounded is False
    assert m_ok.advocate.citations[0].page is None
    assert m_ok.citations[0].grounded is True
    assert m_ok.flagged_for_review is False


@pytest.mark.tier2
async def test_t2_funnel_model_runtime_error_falls_back_to_debate_and_logs_warning(fake_llm, monkeypatch, caplog):
    """When funnel scoring raises RuntimeError, match_company_activity falls back to debate with funnel=None."""
    from arp.research import match_graph
    from arp.research.matcher_agents import AdjudicatorOutput

    monkeypatch.setattr(match_graph, "score_pair", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("models missing")))
    doc = make_source_doc("d1", "c1", "Hydrogen electrolyser sales rose strongly.")
    act = _electrolyser_activity()
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="Hydrogen electrolyser sales")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.9,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="Hydrogen electrolyser sales")],
                )
            ],
        }
    )
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False, models_universe_funnel_enabled=True)
    with caplog.at_level("WARNING"):
        match, _ = await match_graph.match_company_activity(
            CompanyRef(company_id="c1", name="C1"),
            act,
            documents=[doc],
            documents_by_id={doc.doc_id: doc},
            llm=llm,
            settings=settings,
            funnel_thresholds={"k1": 25, "k2": 6, "t_rerank": 1.0, "t_entail": 0.5},
        )
    assert match.funnel is None
    assert match.verdict == "include"
    assert len(llm.calls) == 3
    assert any("Funnel could not run for c1" in rec.message and "models missing" in rec.message for rec in caplog.records)


@pytest.mark.tier2
async def test_t2_revenue_share_exclusion_keyword_and_partial_word_veto(isolated_env, fake_llm):
    """Exclusion keywords ('hydrogen peroxide') and partial-word matches ('Hydrogenics') return unresolved."""
    from arp.research.revenue_exposure.resolver import resolve_company_activity_exposure

    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000100003", source_sha="c" * 64, tags=None, company_id="c_excl", company_name="ChemCo", fact_count=2)
    xstore.write_segments(
        "0000100003",
        [
            make_segment_row("c_excl", "Hydrogen Peroxide", 500.0),
            make_segment_row("c_excl", "Hydrogenics", 500.0),
        ],
    )
    act = _electrolyser_activity()
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    res, _ = await resolve_company_activity_exposure(
        CompanyRef(company_id="c_excl", name="ChemCo"), act, None, documents=[], ctx=ctx, llm=fake_llm({})
    )
    assert res.revenue.source == "unresolved"
    assert res.revenue.value_pct is None


@pytest.mark.tier2
async def test_t2_revenue_share_total_failure_and_cap_at_1_0(isolated_env, fake_llm):
    """Failing sum_matches_total yields unresolved; segment exceeding net total due to reconciling clamps to 1.0."""
    from arp.research.revenue_exposure.resolver import resolve_company_activity_exposure

    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000100004", source_sha="d" * 64, tags=None, company_id="c_nosum", company_name="NoSum", fact_count=1)
    xstore.write_segments(
        "0000100004",
        [make_segment_row("c_nosum", "Hydrogen Systems", 300.0, sum_matches_total=False)],
    )
    act = _electrolyser_activity()
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    r_nosum, _ = await resolve_company_activity_exposure(
        CompanyRef(company_id="c_nosum", name="NoSum"), act, None, documents=[], ctx=ctx, llm=fake_llm({})
    )
    assert r_nosum.revenue.source == "unresolved"

    xstore.set_meta("0000100005", source_sha="e" * 64, tags=None, company_id="c_over", company_name="OverCo", fact_count=1)
    xstore.write_segments(
        "0000100005",
        [make_segment_row("c_over", "Hydrogen Systems", 1100.0, sum_matches_total=True, reconciling=-100.0)],
    )
    r_over, _ = await resolve_company_activity_exposure(
        CompanyRef(company_id="c_over", name="OverCo"), act, None, documents=[], ctx=ctx, llm=fake_llm({})
    )
    assert r_over.revenue.source == "reported"
    assert r_over.revenue.value_pct == 1.0


@pytest.mark.tier2
def test_t2_funnel_tune_cli_refuses_risk_set_and_unknown_set(isolated_pg_db, isolated_env, run_cli):
    """`arp golden-set funnel-tune` rejects risk sets and unknown sets with exit 1 and exact error text."""
    ensure_schema(isolated_pg_db)
    r_risk = run_cli("golden-set", "funnel-tune", "--set", "water_scarcity_exposed")
    assert r_risk.exit_code == 1
    assert "Risk sets can't be scored yet: water_scarcity_exposed" in r_risk.output

    r_unk = run_cli("golden-set", "funnel-tune", "--set", "no_such_set")
    assert r_unk.exit_code == 1
    assert "Golden set not found: no_such_set" in r_unk.output


@pytest.mark.tier2
def test_t2_funnel_tune_cli_failing_holdout_gate_leaves_thresholds_file_unchanged(
    isolated_pg_db, isolated_env, monkeypatch, run_cli
):
    """Failing holdout recall in `arp golden-set funnel-tune` exits 1 and leaves thresholds file byte-identical."""
    from arp import models as arp_models

    ensure_schema(isolated_pg_db)
    set_dir = isolated_env["runs_dir"].parent / "ft_fail"
    docs_dir = isolated_env["documents_dir"] / "ft_fail_docs"
    write_exposure_golden_set(
        set_dir.parent,
        set_dir.name,
        cases=[
            {"case_id": "t1", "company": "TPos", "split": "tune", "label": "core"},
            {"case_id": "h1", "company": "HPos", "split": "holdout", "label": "core"},
        ],
        kind="activity",
        subject="Solar manufacturing",
    )
    (set_dir / "taxonomies" / "tax_ft_fail").mkdir(parents=True, exist_ok=True)
    tax = {
        "taxonomy_id": "tax_ft_fail",
        "name": "FTF",
        "version": 1,
        "status": "draft",
        "derivation_method": "manual",
        "created_at": "2026-11-01T00:00:00Z",
        "theme": {
            "theme_id": "theme_ft_fail",
            "name": "FTF",
            "description": "FTF",
            "activities": [
                {"activity_id": "a1", "name": "Solar", "in_scope_description": "Solar.", "out_of_scope_description": "Coal.", "seed_keywords": ["solar"], "core_sectors": []}
            ],
        },
    }
    (set_dir / "taxonomies" / "tax_ft_fail" / "v1.json").write_text(json.dumps(tax), encoding="utf-8")
    (set_dir / "taxonomies" / "tax_ft_fail" / "latest.json").write_text('{"latest_version": 1}', encoding="utf-8")
    for cid, text in (("t1", "solar high"), ("h1", "solar low")):
        p = docs_dir / cid / "other"
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{cid}.txt").write_text(text, encoding="utf-8")

    thresholds_file = isolated_env["runs_dir"].parent / "ft_unchanged.json"
    original = json.dumps({"default": {"k1": 25, "k2": 6, "t_rerank": 1.0, "t_entail": 0.5}})
    thresholds_file.write_text(original, encoding="utf-8")
    monkeypatch.setenv("ARP_FUNNEL_THRESHOLDS_PATH", str(thresholds_file))
    prov = {"capability": "test", "source": "local"}
    monkeypatch.setattr(
        arp_models, "embed", lambda texts, **_kw: (np.tile(np.array([1.0, 0.0], dtype=np.float32), (len(texts), 1)), prov)
    )
    monkeypatch.setattr(
        arp_models, "rerank", lambda _q, texts, **_kw: ([3.0 if "high" in t else -1.0 for t in texts], prov)
    )
    monkeypatch.setattr(
        arp_models,
        "classify",
        lambda texts, labels, **_kw: ([{lab: (0.9 if "high" in t else 0.1) for lab in labels} for t in texts], prov),
    )

    res = run_cli("golden-set", "funnel-tune", "--set", str(set_dir), "--documents-dir", str(docs_dir), "--min-recall", "0.95")
    assert res.exit_code == 1
    assert "thresholds not written." in res.output
    assert thresholds_file.read_text(encoding="utf-8") == original


@pytest.mark.tier2
async def test_t2_revenue_share_resume_respects_creation_time_manifest_param(
    isolated_pg_db, isolated_env, monkeypatch, fake_llm
):
    """Resuming a theme run with manifest.params['theme_revenue_share']=False keeps revenue_exposure=None even if env is True."""
    from arp.ingestion.registry import DocumentSourceRegistry
    from arp.research.pipeline import resume_theme_run
    from arp.schemas.taxonomy import DerivationMethod
    from arp.schemas.thematic import ThemeDefinition
    from arp.storage.taxonomy_store import TaxonomyStore

    ensure_schema(isolated_pg_db)
    _seed_xbrl_segments(isolated_env["xbrl_dir"], cik="0000100001", company_id="c_rev")

    act = _electrolyser_activity()
    tstore = TaxonomyStore(isolated_env["taxonomies_dir"], dsn=isolated_pg_db)
    tax = tstore.create(
        "Resume H2",
        ThemeDefinition(theme_id="t_res_h2", name="Resume H2", description="H2", activities=[act]),
        DerivationMethod.MANUAL,
    )
    ratified = tstore.ratify(tax.taxonomy_id, tax.version, ratified_by="ada")
    schema = release_taxonomy_schema(isolated_pg_db, ratified)

    run_store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    run_id = "run_resume_rev_off"
    run_store.save_manifest(
        RunManifest(
            run_id=run_id,
            run_type="theme",
            status=JobStatus.RUNNING,
            created_at="2026-11-01T00:00:00+00:00",
            company_count=1,
            params={
                "theme_revenue_share": False,
                "extraction_schema_id": schema.schema_id,
                "extraction_schema_version": schema.version,
                "use_sample_io": False,
            },
        )
    )
    run_store.save_companies(run_id, [CompanyRef(company_id="c_rev", name="RevCo")])
    (run_store.run_dir(run_id) / "theme.json").write_text(ratified.theme.model_dump_json(indent=2), encoding="utf-8")

    monkeypatch.setenv("ARP_THEME_REVENUE_SHARE_ENABLED", "true")
    settings = Settings(
        postgres_dsn=isolated_pg_db,
        runs_dir=isolated_env["runs_dir"],
        xbrl_dir=isolated_env["xbrl_dir"],
        hybrid_retrieval_enabled=False,
        rerank_enabled=False,
        theme_revenue_share_enabled=True,
    )
    assert settings.theme_revenue_share_enabled is True
    await resume_theme_run(
        run_id,
        llm=fake_llm({}),
        registry=DocumentSourceRegistry([]),
        settings=settings,
        run_store=run_store,
    )
    results = run_store.read_results(run_id)
    assert len(results) == 1
    assert results[0]["company_matches"][0]["revenue_exposure"] is None
