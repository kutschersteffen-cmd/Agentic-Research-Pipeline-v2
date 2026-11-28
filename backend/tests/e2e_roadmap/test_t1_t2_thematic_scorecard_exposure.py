"""Area 10 (Features 14, 15, 16, 21, 22 / PRs F6 & F12): Quick Fixes, Scorecard, Calibration, Exposure & Relation."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest

from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from tests.e2e_roadmap.helpers import (
    BACKEND_ROOT,
    extract_jsx_visible_text,
    make_citation,
    make_source_doc,
    read_frontend_text,
    write_exposure_golden_set,
)


def _seed_exposure_run(dsn: str, runs_dir: Path, run_id: str = "run_exp_1") -> None:
    store = RunStore(dsn, runs_dir)
    store.save_manifest(
        RunManifest(
            run_id=run_id,
            run_type="theme",
            status=JobStatus.COMPLETED,
            created_at="2026-11-01T00:00:00+00:00",
            company_count=4,
            params={},
        )
    )
    store.save_companies(
        run_id,
        [
            CompanyRef(company_id="c_alpha", name="Alpha"),
            CompanyRef(company_id="c_beta", name="Beta"),
            CompanyRef(company_id="c_gamma", name="Gamma"),
            CompanyRef(company_id="c_delta", name="Delta"),
        ],
    )
    (store.run_dir(run_id) / "theme.json").write_text(
        json.dumps(
            {
                "theme_id": "t_exp",
                "name": "Clean Power",
                "description": "Clean power theme.",
                "activities": [
                    {
                        "activity_id": "a_core",
                        "name": "Core Tech",
                        "in_scope_description": "Makes core tech.",
                        "out_of_scope_description": "Other.",
                        "tier": "core",
                        "core_sectors": [],
                    },
                    {
                        "activity_id": "a_enab",
                        "name": "Enabling Supply",
                        "in_scope_description": "Supplies parts.",
                        "out_of_scope_description": "Other.",
                        "tier": "enabling",
                        "core_sectors": [],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    rows = [
        {
            "_key": "c_alpha",
            "company_id": "c_alpha",
            "name": "Alpha",
            "company_matches": [
                {
                    "company_id": "c_alpha",
                    "name": "Alpha",
                    "activity_id": "a_core",
                    "activity_name": "Core Tech",
                    "verdict": "include",
                    "confidence": 0.9,
                    "exposure_estimate": "pure_play",
                    "adjudicator_rationale": "Core pure-play manufacturer.",
                    "revenue_exposure": {"revenue": {"source": "extracted", "value_pct": 0.82}, "capex": {"source": "extracted", "value_pct": 0.37}},
                }
            ],
        },
        {
            "_key": "c_beta",
            "company_id": "c_beta",
            "name": "Beta",
            "company_matches": [
                {
                    "company_id": "c_beta",
                    "name": "Beta",
                    "activity_id": "a_enab",
                    "activity_name": "Enabling Supply",
                    "verdict": "include",
                    "confidence": 0.8,
                    "exposure_estimate": "significant",
                    "adjudicator_rationale": "Enabling supplier.",
                    "revenue_exposure": {
                        "revenue": {"source": "modelled", "value_pct": 0.08, "low_pct": 0.05, "high_pct": 0.11}
                    },
                }
            ],
        },
        {
            "_key": "c_gamma",
            "company_id": "c_gamma",
            "name": "Gamma",
            "company_matches": [
                {
                    "company_id": "c_gamma",
                    "name": "Gamma",
                    "activity_id": "a_core",
                    "activity_name": "Core Tech",
                    "verdict": "include",
                    "confidence": 0.85,
                    "exposure_estimate": "significant",
                    "adjudicator_rationale": "Operates core technology assets.",
                    "relation": "operates",
                }
            ],
        },
        {
            "_key": "c_delta",
            "company_id": "c_delta",
            "name": "Delta",
            "company_matches": [
                {
                    "company_id": "c_delta",
                    "name": "Delta",
                    "activity_id": "a_core",
                    "activity_name": "Core Tech",
                    "verdict": "exclude",
                    "confidence": 0.95,
                    "exposure_estimate": "none",
                    "adjudicator_rationale": "No theme exposure.",
                }
            ],
        },
    ]
    for row in rows:
        store.append_result(run_id, row)


def _write_golden_set(set_dir: Path, docs_dir: Path, *, set_id: str = "fixture_set") -> None:
    write_exposure_golden_set(
        set_dir.parent,
        set_dir.name,
        cases=[
            {"case_id": "c1", "company": "CoreCo", "split": "tune", "label": "core"},
            {"case_id": "c2", "company": "NotCo", "split": "tune", "label": "not"},
            {"case_id": "h1", "company": "HoldCore", "split": "holdout", "label": "core"},
            {"case_id": "h2", "company": "HoldNot", "split": "holdout", "label": "not"},
        ],
        kind="activity",
        subject="Manufactures electrolysers",
    )
    # Override set_id in cases.json to match requested set_id
    cases_path = set_dir / "cases.json"
    cases_doc = json.loads(cases_path.read_text(encoding="utf-8"))
    cases_doc["set_id"] = set_id
    cases_path.write_text(json.dumps(cases_doc, indent=2), encoding="utf-8")

    (set_dir / "taxonomies" / f"tax_{set_id}").mkdir(parents=True, exist_ok=True)
    tax = {
        "taxonomy_id": f"tax_{set_id}",
        "name": "Fixture Set",
        "version": 1,
        "status": "draft",
        "derivation_method": "manual",
        "created_at": "2026-11-01T00:00:00+00:00",
        "theme": {
            "theme_id": f"theme_{set_id}",
            "name": "Fixture Set",
            "description": "Electrolysers.",
            "activities": [
                {
                    "activity_id": "act_elec",
                    "name": "Electrolyser Mfg",
                    "in_scope_description": "Manufactures electrolysers.",
                    "out_of_scope_description": "Buys hydrogen.",
                    "seed_keywords": ["electrolyser"],
                    "core_sectors": [],
                }
            ],
        },
    }
    (set_dir / "taxonomies" / f"tax_{set_id}" / "v1.json").write_text(json.dumps(tax), encoding="utf-8")
    (set_dir / "taxonomies" / f"tax_{set_id}" / "latest.json").write_text('{"latest_version": 1}', encoding="utf-8")
    for cid in ("c1", "c2", "h1", "h2"):
        p = docs_dir / cid / "other"
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{cid}.txt").write_text(f"{cid} electrolyser operations overview.", encoding="utf-8")


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (8 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_quick_fixes_theme_builder_and_layers_table_copy_and_defaults():
    """ThemeBuilder & ThemeLayersTable reflect #744 quick fixes: empty start, exposure_desc, 1-decimal, plain copy."""
    tb = read_frontend_text("src/pages/ThemeBuilder.tsx")
    layers = read_frontend_text("src/components/ThemeLayersTable.tsx")
    assert "Sort: strongest exposure first" in tb
    assert "exposure_desc" in tb
    assert "Also find companies linked to the theme through supply chains (uses sample data)" in tb
    assert "Revenue and capital spending file (CSV)" in tb
    assert "Match activities to file labels" in tb
    assert "toFixed(1)" in layers


@pytest.mark.tier1
def test_t1_scorecard_ai_datacentre_taxonomy_uses_core_sectors_and_runs_cli(
    isolated_pg_db, isolated_env, standins_dir, run_cli
):
    """Repo golden set `ai_datacentre_operators` uses core_sectors and `arp golden-set theme` runs cleanly."""
    ensure_schema(isolated_pg_db)
    gs_root = BACKEND_ROOT / "tests" / "golden"
    matches = list(gs_root.rglob("tax_ai_datacentre_operators/v1.json"))
    assert len(matches) == 1, f"Expected tax_ai_datacentre_operators/v1.json under {gs_root}"
    doc = json.loads(matches[0].read_text(encoding="utf-8"))
    acts = doc["theme"]["activities"]
    assert acts and all("core_isic_codes" not in a and "core_sectors" in a for a in acts)

    empty_docs = isolated_env["documents_dir"] / "empty"
    empty_docs.mkdir(parents=True, exist_ok=True)
    out_json = isolated_env["runs_dir"].parent / "dc_report.json"
    res = run_cli(
        "golden-set",
        "theme",
        "--set",
        "ai_datacentre_operators",
        "--documents-dir",
        str(empty_docs),
        "--split",
        "tune",
        "--out",
        str(out_json),
    )
    assert res.exit_code == 0, res.output
    assert "split: tune" in res.output
    assert standins_dir.read_calls() == []
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["taxonomy_id"] == "tax_ai_datacentre_operators"
    assert report["taxonomy_version"] == 1


@pytest.mark.tier1
def test_t1_scorecard_cli_writes_holdout_scorecard_and_omits_on_tune_only(
    isolated_pg_db, isolated_env, standins_dir, run_cli
):
    """`arp golden-set theme` writes holdout JSON to scorecards_dir on holdout, never on --split tune."""
    ensure_schema(isolated_pg_db)
    set_dir = isolated_env["runs_dir"].parent / "golden_f"
    docs_dir = isolated_env["documents_dir"] / "golden_docs"
    _write_golden_set(set_dir, docs_dir)
    standins_dir.write_model(
        "AgentOpinion",
        [
            {"output": {"stance": "for", "rationale": "r", "exposure_estimate": "pure_play", "citations": []}},
            {"output": {"stance": "against", "rationale": "r", "exposure_estimate": "none", "citations": []}},
        ],
    )
    standins_dir.write_model(
        "AdjudicatorOutput",
        [
            {
                "output": {
                    "verdict": "include",
                    "confidence": 0.92,
                    "exposure_estimate": "pure_play",
                    "adjudicator_rationale": "r",
                    "citations": [],
                }
            },
            {
                "output": {
                    "verdict": "exclude",
                    "confidence": 0.91,
                    "exposure_estimate": "none",
                    "adjudicator_rationale": "r",
                    "citations": [],
                }
            },
        ],
    )

    tune_out = isolated_env["runs_dir"].parent / "tune.json"
    r_tune = run_cli(
        "golden-set", "theme", "--set", str(set_dir), "--documents-dir", str(docs_dir), "--split", "tune", "--out", str(tune_out)
    )
    assert r_tune.exit_code == 0, r_tune.output
    assert not list(isolated_env["scorecards_dir"].glob("*.json")) if isolated_env["scorecards_dir"].exists() else True

    r_hold = run_cli(
        "golden-set", "theme", "--set", str(set_dir), "--documents-dir", str(docs_dir), "--split", "holdout"
    )
    assert r_hold.exit_code == 0, r_hold.output
    stored = isolated_env["scorecards_dir"] / "tax_fixture_set_v1.json"
    assert stored.is_file()
    data = json.loads(stored.read_text(encoding="utf-8"))
    assert "holdout" in data["splits"]


@pytest.mark.tier1
def test_t1_exposure_rollup_endpoint_tiers_order_ranges_momentum_and_zero_llm(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """GET /api/themes/runs/{id}/exposure rolls up tiers, modelled ranges, roles, momentum with 0 LLM calls."""
    ensure_schema(isolated_pg_db)
    _seed_exposure_run(isolated_pg_db, isolated_env["runs_dir"])
    set_principal("viewer", "vic", "Vic")

    r = api_client.get("/api/themes/runs/run_exp_1/exposure")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_id"] == "run_exp_1"
    assert body["thresholds"] == {"pure_play": 0.7, "majority": 0.5, "partial": 0.05}
    names = [row["name"] for row in body["rows"]]
    assert names == ["Alpha", "Beta", "Gamma", "Delta"]

    by_name = {row["name"]: row for row in body["rows"]}
    assert by_name["Alpha"]["tier"] == "pure_play"
    assert by_name["Alpha"]["share"] == 0.82
    assert by_name["Alpha"]["share_basis"] == "extracted"
    assert by_name["Alpha"]["role"] == "maker"
    assert by_name["Alpha"]["momentum"] == 0.37
    assert by_name["Alpha"]["momentum_band"] == "medium"

    assert by_name["Beta"]["tier"] == "partial"
    assert by_name["Beta"]["share_low"] == 0.05 and by_name["Beta"]["share_high"] == 0.11
    assert by_name["Beta"]["role"] == "supplier"

    assert by_name["Gamma"]["tier"] == "partial"
    assert by_name["Gamma"]["share_basis"] == "label"
    assert by_name["Gamma"]["role"] == "operator"

    assert by_name["Delta"]["tier"] == "out"
    assert standins_dir.read_calls() == []


@pytest.mark.tier1
def test_t1_exposure_rollup_respects_live_tier_threshold_env_vars(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal
):
    """Changing ARP_THEME_TIER_* env vars re-tiers companies at read time without rerunning LLM."""
    from arp.config import get_settings

    ensure_schema(isolated_pg_db)
    _seed_exposure_run(isolated_pg_db, isolated_env["runs_dir"])
    monkeypatch.setenv("ARP_THEME_TIER_PURE_PLAY", "0.9")
    monkeypatch.setenv("ARP_THEME_TIER_PARTIAL", "0.1")
    get_settings.cache_clear()

    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/themes/runs/run_exp_1/exposure")
    assert r.status_code == 200, r.text
    by_name = {row["name"]: row for row in r.json()["rows"]}
    assert by_name["Alpha"]["tier"] == "majority"
    assert by_name["Beta"]["tier"] == "ecosystem"
    assert by_name["Gamma"]["tier"] == "partial"


@pytest.mark.tier1
def test_t1_calibrate_cli_pools_tune_bins_to_settings_path(isolated_pg_db, isolated_env, run_cli):
    """`arp golden-set calibrate --report ...` pools tune bins and writes ARP_CONFIDENCE_CALIBRATION_PATH."""
    ensure_schema(isolated_pg_db)
    r1 = isolated_env["runs_dir"].parent / "r1.json"
    r2 = isolated_env["runs_dir"].parent / "r2.json"
    r1.write_text(
        json.dumps(
            {
                "set_id": "s1",
                "taxonomy_id": "t1",
                "taxonomy_version": 1,
                "created_at": "2026-11-01T00:00:00Z",
                "splits": {
                    "tune": {
                        "confidence": [
                            {"low": 0.9, "high": 1.0, "calls": 4, "correct": 3, "rate": 0.75},
                            {"low": 0.7, "high": 0.9, "calls": 3, "correct": 2, "rate": 0.667},
                            {"low": 0.5, "high": 0.7, "calls": 2, "correct": 0, "rate": 0.0},
                            {"low": 0.0, "high": 0.5, "calls": 0, "correct": 0, "rate": None},
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    r2.write_text(
        json.dumps(
            {
                "set_id": "s2",
                "taxonomy_id": "t2",
                "taxonomy_version": 1,
                "created_at": "2026-11-02T00:00:00Z",
                "splits": {
                    "tune": {
                        "confidence": [
                            {"low": 0.9, "high": 1.0, "calls": 2, "correct": 2, "rate": 1.0},
                            {"low": 0.7, "high": 0.9, "calls": 2, "correct": 2, "rate": 1.0},
                            {"low": 0.5, "high": 0.7, "calls": 3, "correct": 1, "rate": 0.333},
                            {"low": 0.0, "high": 0.5, "calls": 0, "correct": 0, "rate": None},
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    res = run_cli("golden-set", "calibrate", "--report", str(r1), "--report", str(r2))
    assert res.exit_code == 0, res.output
    assert "0.90-1.00: rate 0.833 from 6 calls" in res.output
    assert "0.00-0.50: 0 calls, too few; raw confidence kept" in res.output

    cal_path = isolated_env["confidence_calibration_path"]
    assert cal_path.is_file()
    cal = json.loads(cal_path.read_text(encoding="utf-8"))
    assert [b["rate"] for b in cal["bins"]] == [0.833, 0.8, 0.2, None]


@pytest.mark.tier1
async def test_t1_calibrated_confidence_routes_review_threshold_in_matcher(isolated_env, fake_llm):
    """Matcher reads ARP_CONFIDENCE_CALIBRATION_PATH, sets calibrated_confidence, and routes review on it."""
    from arp.config import Settings
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput
    from arp.schemas.thematic import ActivityDefinition, AgentOpinion

    cal_path = isolated_env["confidence_calibration_path"]
    cal_path.parent.mkdir(parents=True, exist_ok=True)
    cal_path.write_text(
        json.dumps(
            {
                "created_at": "2026-11-01T00:00:00Z",
                "reports": ["r1.json"],
                "bins": [
                    {"low": 0.9, "high": 1.0, "calls": 6, "correct": 5, "rate": 0.833},
                    {"low": 0.7, "high": 0.9, "calls": 5, "correct": 4, "rate": 0.8},
                    {"low": 0.5, "high": 0.7, "calls": 5, "correct": 1, "rate": 0.2},
                    {"low": 0.0, "high": 0.5, "calls": 0, "correct": 0, "rate": None},
                ],
            }
        ),
        encoding="utf-8",
    )

    doc = make_source_doc("d1", "c1", "We manufacture PEM electrolysers at scale.")
    act = ActivityDefinition(
        activity_id="a1",
        name="Electrolyser",
        in_scope_description="Makes electrolysers.",
        out_of_scope_description="Buys them.",
        seed_keywords=["electrolysers"],
    )
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="We manufacture PEM electrolysers")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.65,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="We manufacture PEM electrolysers")],
                )
            ],
        }
    )
    settings = Settings(
        hybrid_retrieval_enabled=False,
        rerank_enabled=False,
        confidence_calibration_path=cal_path,
    )
    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=settings,
    )
    assert match.confidence == 0.65
    assert match.calibrated_confidence == 0.2
    assert match.flagged_for_review is True


@pytest.mark.tier1
async def test_t1_judge_relation_propagates_to_company_match_and_exposure_role(
    isolated_pg_db, isolated_env, api_client, set_principal, fake_llm
):
    """AdjudicatorOutput.relation='buys' copies onto CompanyMatch.relation and maps to role='adopter' via /exposure."""
    from arp.config import Settings
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput
    from arp.schemas.thematic import ActivityDefinition, AgentOpinion

    ensure_schema(isolated_pg_db)
    doc = make_source_doc("d1", "c_nu", "Nu buys electrolysers from third-party suppliers.")
    act = ActivityDefinition(
        activity_id="a1",
        name="Electrolyser",
        in_scope_description="Makes electrolysers.",
        out_of_scope_description="Other.",
        seed_keywords=["electrolysers"],
    )
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="Nu buys electrolysers")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.9,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    relation="buys",
                    citations=[make_citation(doc_id="d1", quote="Nu buys electrolysers")],
                )
            ],
        }
    )
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False)
    match, _ = await match_company_activity(
        CompanyRef(company_id="c_nu", name="Nu"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=settings,
    )
    assert match.relation == "buys"

    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(run_id="r_rel_buys", run_type="theme", status=JobStatus.COMPLETED, created_at="2026-11-01T00:00:00Z", company_count=1)
    )
    store.save_companies("r_rel_buys", [CompanyRef(company_id="c_nu", name="Nu")])
    store.append_result(
        "r_rel_buys",
        {"_key": "c_nu", "company_id": "c_nu", "name": "Nu", "company_matches": [match.model_dump(mode="json")]},
    )
    set_principal("viewer", "vic", "Vic")
    exp_res = api_client.get("/api/themes/runs/r_rel_buys/exposure")
    assert exp_res.status_code == 200, exp_res.text
    assert exp_res.json()["rows"][0]["role"] == "adopter"


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (8 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_quick_fixes_no_legacy_jargon_or_product_wording_in_theme_builder():
    """ThemeBuilder drops legacy jargon ('bundled sample dataset', 'Revenue/CapEx catalogue (CSV)') and 'product' copy."""
    tb = read_frontend_text("src/pages/ThemeBuilder.tsx")
    assert "bundled sample dataset" not in tb
    assert "Revenue/CapEx catalogue (CSV)" not in tb
    visible = extract_jsx_visible_text(tb)
    assert not re.search(r"\bproduct\b", visible, re.IGNORECASE), "Unexpected 'product' copy in ThemeBuilder.tsx"


@pytest.mark.tier2
def test_t2_scorecard_cli_rejects_gate_with_tune_only_and_unknown_set_before_llm(
    isolated_pg_db, isolated_env, standins_dir, run_cli
):
    """--min-precision with --split tune, unknown set, and unknown taxonomy exit 1 with 0 LLM calls."""
    ensure_schema(isolated_pg_db)
    r_gate = run_cli("golden-set", "theme", "--set", "ai_datacentre_operators", "--split", "tune", "--min-precision", "0.5")
    assert r_gate.exit_code == 1
    assert "The gate needs the holdout split." in r_gate.output

    r_set = run_cli("golden-set", "theme", "--set", "no_such_set")
    assert r_set.exit_code == 1
    assert "Golden set not found: no_such_set" in r_set.output

    r_tax = run_cli("golden-set", "theme", "--set", "ai_datacentre_operators", "--taxonomy", "tax_nope")
    assert r_tax.exit_code == 1
    assert "Taxonomy not found: tax_nope" in r_tax.output
    assert standins_dir.read_calls() == []


@pytest.mark.tier2
def test_t2_scorecard_cli_gate_failure_exits_1_but_still_saves_holdout_scorecard(
    isolated_pg_db, isolated_env, standins_dir, run_cli
):
    """Failing --min-precision prints exact gate message, exits 1, and still stores holdout scorecard."""
    ensure_schema(isolated_pg_db)
    set_dir = isolated_env["runs_dir"].parent / "golden_fail_gate"
    docs_dir = isolated_env["documents_dir"] / "golden_fail_docs"
    _write_golden_set(set_dir, docs_dir, set_id="gate_fail_set")
    standins_dir.write_model(
        "AgentOpinion",
        [
            {"output": {"stance": "for", "rationale": "r", "exposure_estimate": "pure_play", "citations": []}},
            {"output": {"stance": "against", "rationale": "r", "exposure_estimate": "none", "citations": []}},
        ],
    )
    standins_dir.write_model(
        "AdjudicatorOutput",
        {
            "output": {
                "verdict": "include",
                "confidence": 0.9,
                "exposure_estimate": "pure_play",
                "adjudicator_rationale": "r",
                "citations": [],
            }
        },
    )
    res = run_cli(
        "golden-set", "theme", "--set", str(set_dir), "--documents-dir", str(docs_dir), "--split", "holdout", "--min-precision", "0.95"
    )
    assert res.exit_code == 1
    assert "Holdout precision" in res.output and "is below 0.95." in res.output
    assert (isolated_env["scorecards_dir"] / "tax_gate_fail_set_v1.json").is_file()


@pytest.mark.tier2
def test_t2_exposure_endpoint_auth_401_and_404_for_unknown_or_non_theme_run(
    isolated_pg_db, isolated_env, api_client, set_principal, clear_auth
):
    """GET /exposure returns 401 when unauth and 404 with exact detail for unknown or extraction run."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(run_id="r_ext_only", run_type="extraction", status=JobStatus.COMPLETED, created_at="2026-11-01T00:00:00Z", company_count=0)
    )
    clear_auth()
    r401 = api_client.get("/api/themes/runs/r_ext_only/exposure")
    assert r401.status_code == 401

    set_principal("viewer", "vic", "Vic")
    r_unk = api_client.get("/api/themes/runs/nope/exposure")
    assert r_unk.status_code == 404 and r_unk.json()["detail"] == "unknown theme run 'nope'"

    r_ext = api_client.get("/api/themes/runs/r_ext_only/exposure")
    assert r_ext.status_code == 404 and r_ext.json()["detail"] == "unknown theme run 'r_ext_only'"


@pytest.mark.tier2
def test_t2_exposure_endpoint_returns_503_on_invalid_tier_thresholds(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal
):
    """Invalid ARP_THEME_TIER_* values return HTTP 503 with exact spec validation messages."""
    from arp.config import get_settings

    ensure_schema(isolated_pg_db)
    _seed_exposure_run(isolated_pg_db, isolated_env["runs_dir"])
    set_principal("viewer", "vic", "Vic")

    monkeypatch.setenv("ARP_THEME_TIER_PURE_PLAY", "1.5")
    get_settings.cache_clear()
    r1 = api_client.get("/api/themes/runs/run_exp_1/exposure")
    assert r1.status_code == 503
    assert r1.json()["detail"] == "ARP_THEME_TIER_PURE_PLAY must be greater than 0 and at most 1"

    monkeypatch.setenv("ARP_THEME_TIER_PURE_PLAY", "0.7")
    monkeypatch.setenv("ARP_THEME_TIER_MAJORITY", "0.8")
    get_settings.cache_clear()
    r2 = api_client.get("/api/themes/runs/run_exp_1/exposure")
    assert r2.status_code == 503
    assert r2.json()["detail"] == "ARP_THEME_TIER_PARTIAL < ARP_THEME_TIER_MAJORITY < ARP_THEME_TIER_PURE_PLAY is required"


@pytest.mark.tier2
def test_t2_exposure_caps_share_sum_at_1_and_handles_missing_theme_json(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Summed shares > 1.0 clamp to 1.0 and missing theme.json defaults activity tier to core (maker)."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(run_id="r_clamp", run_type="theme", status=JobStatus.COMPLETED, created_at="2026-11-01T00:00:00Z", company_count=1)
    )
    store.save_companies("r_clamp", [CompanyRef(company_id="c1", name="CapCo")])
    store.append_result(
        "r_clamp",
        {
            "_key": "c1",
            "company_id": "c1",
            "name": "CapCo",
            "company_matches": [
                {
                    "company_id": "c1",
                    "name": "CapCo",
                    "activity_id": "a1",
                    "activity_name": "A1",
                    "verdict": "include",
                    "confidence": 0.9,
                    "exposure_estimate": "pure_play",
                    "adjudicator_rationale": "Reported segment share.",
                    "revenue_exposure": {"revenue": {"source": "reported", "value_pct": 0.7}},
                },
                {
                    "company_id": "c1",
                    "name": "CapCo",
                    "activity_id": "a2",
                    "activity_name": "A2",
                    "verdict": "include",
                    "confidence": 0.9,
                    "exposure_estimate": "pure_play",
                    "adjudicator_rationale": "Reported segment share.",
                    "revenue_exposure": {"revenue": {"source": "reported", "value_pct": 0.6}},
                },
            ],
        },
    )
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/themes/runs/r_clamp/exposure")
    assert r.status_code == 200, r.text
    row = r.json()["rows"][0]
    assert row["share"] == 1.0
    assert row["role"] == "maker"


@pytest.mark.tier2
def test_t2_calibrate_cli_rejects_holdout_only_report_and_handles_sparse_bins(isolated_pg_db, isolated_env, run_cli):
    """Report missing splits.tune exits 1 without writing; bins with <5 calls write rate: null."""
    ensure_schema(isolated_pg_db)
    h_only = isolated_env["runs_dir"].parent / "holdout_only.json"
    h_only.write_text(json.dumps({"splits": {"holdout": {"confidence": []}}}), encoding="utf-8")
    r_err = run_cli("golden-set", "calibrate", "--report", str(h_only))
    assert r_err.exit_code == 1
    assert "has no tune split." in r_err.output
    assert not isolated_env["confidence_calibration_path"].exists()

    sparse = isolated_env["runs_dir"].parent / "sparse.json"
    sparse.write_text(
        json.dumps(
            {
                "splits": {
                    "tune": {
                        "confidence": [
                            {"low": 0.9, "high": 1.0, "calls": 2, "correct": 2, "rate": 1.0},
                            {"low": 0.7, "high": 0.9, "calls": 1, "correct": 1, "rate": 1.0},
                            {"low": 0.5, "high": 0.7, "calls": 2, "correct": 1, "rate": 0.5},
                            {"low": 0.0, "high": 0.5, "calls": 0, "correct": 0, "rate": None},
                        ]
                    },
                    "holdout": {
                        "confidence": [{"low": 0.9, "high": 1.0, "calls": 20, "correct": 20, "rate": 1.0}]
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    r_ok = run_cli("golden-set", "calibrate", "--report", str(sparse))
    assert r_ok.exit_code == 0, r_ok.output
    cal = json.loads(isolated_env["confidence_calibration_path"].read_text(encoding="utf-8"))
    assert all(b["rate"] is None for b in cal["bins"])


@pytest.mark.tier2
async def test_t2_corrupt_calibration_and_missing_relation_fall_back_gracefully(isolated_env, fake_llm, caplog):
    """Malformed calibration JSON logs warning and leaves calibrated_confidence=None; omitted relation stays None."""
    from arp.config import Settings
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput
    from arp.schemas.thematic import ActivityDefinition, AgentOpinion

    bad_cal = isolated_env["confidence_calibration_path"]
    bad_cal.parent.mkdir(parents=True, exist_ok=True)
    bad_cal.write_text("not valid json {{{", encoding="utf-8")

    doc = make_source_doc("d1", "c1", "We build electrolyser systems.")
    act = ActivityDefinition(
        activity_id="a1",
        name="Electrolyser",
        in_scope_description="Makes electrolysers.",
        out_of_scope_description="Other.",
        seed_keywords=["electrolyser"],
    )
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="We build electrolyser systems")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.85,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="We build electrolyser systems")],
                )
            ],
        }
    )
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False, confidence_calibration_path=bad_cal)
    with caplog.at_level(logging.WARNING):
        match, _ = await match_company_activity(
            CompanyRef(company_id="c1", name="C1"),
            act,
            documents=[doc],
            documents_by_id={doc.doc_id: doc},
            llm=llm,
            settings=settings,
        )
    assert match.calibrated_confidence is None
    assert match.relation is None
    assert match.flagged_for_review is False
    assert any(rec.levelno >= logging.WARNING for rec in caplog.records)
