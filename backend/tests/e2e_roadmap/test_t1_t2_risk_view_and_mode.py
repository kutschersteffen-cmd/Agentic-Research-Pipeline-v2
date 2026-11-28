"""Area 12 (Features 17, 23, 25, 26 / PRs F6, F12, F15, F16): Risk View CLI, Risk Mode API, Risk Scorecard & UI Bundle."""

from __future__ import annotations

import json

import numpy as np
import pytest

from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.schemas.common import JobStatus, RunManifest
from tests.e2e_roadmap.helpers import BACKEND_ROOT, make_source_doc, read_frontend_text, read_openapi

SAMPLE_10K_HTML = """
<html><body>
<h2>Item 1A. Risk Factors</h2>
<h3>Industry Risk Factors</h3>
<p><strong>Prolonged water scarcity in arid operating basins could disrupt our semiconductor fabrication plants.</strong>
Our fabs rely on municipal water supplies. We have installed closed-loop water recycling systems across three facilities.</p>
<h2>Item 1B. Unresolved Staff Comments</h2>
<p>None.</p>
</body></html>
"""


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (7 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_risk_view_cli_lives_in_entrypoint_and_runs_without_postgres(
    isolated_env, standins_dir, monkeypatch, run_cli
):
    """arp risk-view run executes via arp/cli/risk_view.py without Postgres, grounding mitigations & NLI theme."""
    from arp import models as arp_models
    from arp.cli import risk_view as rv_cli

    assert rv_cli is not None
    monkeypatch.delenv("ARP_POSTGRES_DSN", raising=False)
    prov = {"capability": "nli", "source": "local"}
    monkeypatch.setattr(
        arp_models,
        "classify",
        lambda texts, labels, **_kw: ([{lab: (0.9 if "water" in lab.lower() else 0.1) for lab in labels} for _ in texts], prov),
    )

    filing = isolated_env["runs_dir"].parent / "k1.html"
    filing.write_text(SAMPLE_10K_HTML, encoding="utf-8")
    out_dir = isolated_env["runs_dir"].parent / "rv_out"
    standins_dir.write_model(
        "MitigationQuotes",
        {
            "output": {
                "quotes": [
                    "We have installed closed-loop water recycling systems across three facilities.",
                    "Fabricated ungrounded mitigation quote.",
                ]
            }
        },
    )

    res = run_cli("risk-view", "run", "--input", str(filing), "--company", "c_semi", "--year", "2025", "--out", str(out_dir))
    assert res.exit_code == 0, res.output
    out_file = out_dir / "c_semi" / "2025.json"
    assert out_file.is_file()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["status"] == "ok"
    assert data["company_id"] == "c_semi"
    assert data["fiscal_year"] == 2025
    assert data["dropped_quotes"] == 1
    assert len(data["risks"]) >= 1
    assert data["risks"][0]["section"] == "Item 1A"
    assert "page" not in data["risks"][0]
    assert len(data["risks"][0]["mitigations"]) == 1


@pytest.mark.tier1
def test_t1_risk_view_yoy_prior_comparison_labels_same_reworded_new_and_dropped(
    isolated_env, standins_dir, monkeypatch, run_cli
):
    """`arp risk-view run --prior` classifies YoY changes using >=0.85 same, >=0.60 reworded, <0.60 new, plus dropped."""
    from arp import models as arp_models
    from arp.retrieval import embeddings

    monkeypatch.delenv("ARP_POSTGRES_DSN", raising=False)
    prov = {"capability": "nli", "source": "local"}
    monkeypatch.setattr(
        arp_models, "classify", lambda texts, labels, **_kw: ([{lab: 0.2 for lab in labels} for _ in texts], prov)
    )
    standins_dir.write_model("MitigationQuotes", {"output": {"quotes": []}})

    def fake_embed(texts, **_kw):
        vecs = []
        for t in texts:
            low = t.lower()
            if "identical risk" in low:
                vecs.append([1.0, 0.0, 0.0, 0.0, 0.0])
            elif "prior supply" in low:
                vecs.append([0.0, 1.0, 0.0, 0.0, 0.0])
            elif "reworded supply" in low:
                vecs.append([0.0, 0.75, 0.66, 0.0, 0.0])
            elif "brand new" in low:
                vecs.append([0.0, 0.0, 0.0, 1.0, 0.0])
            else:
                vecs.append([0.0, 0.0, 0.0, 0.0, 1.0])
        return np.array(vecs, dtype=np.float32)

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)

    prior_file = isolated_env["runs_dir"].parent / "prior.json"
    prior_file.write_text(
        json.dumps(
            {
                "company_id": "c_yoy",
                "fiscal_year": 2024,
                "source": "prior.html",
                "status": "ok",
                "risks": [
                    {"id": "p1", "heading": "Identical risk factor exceeding forty characters in length for matching.", "theme": "other", "mitigations": []},
                    {"id": "p2", "heading": "Prior supply chain concentration risk exceeding forty characters in length.", "theme": "other", "mitigations": []},
                    {"id": "p3", "heading": "Retired legacy risk factor exceeding forty characters that disappeared.", "theme": "other", "mitigations": []},
                ],
                "dropped_quotes": 0,
            }
        ),
        encoding="utf-8",
    )
    curr_html = """<html><body><h2>Item 1A. Risk Factors</h2>
    <p><strong>Identical risk factor exceeding forty characters in length for matching.</strong> Details.</p>
    <p><strong>Reworded supply chain concentration risk exceeding forty characters in length.</strong> Details.</p>
    <p><strong>Brand new cyber risk factor exceeding forty characters in length this year.</strong> Details.</p>
    <h2>Item 1B. Unresolved Staff Comments</h2></body></html>"""
    curr_file = isolated_env["runs_dir"].parent / "curr.html"
    curr_file.write_text(curr_html, encoding="utf-8")
    out_dir = isolated_env["runs_dir"].parent / "yoy_out"

    res = run_cli(
        "risk-view", "run", "--input", str(curr_file), "--company", "c_yoy", "--year", "2025", "--out", str(out_dir), "--prior", str(prior_file)
    )
    assert res.exit_code == 0, res.output
    risks = json.loads((out_dir / "c_yoy" / "2025.json").read_text(encoding="utf-8"))["risks"]
    changes = {r["change"] for r in risks}
    assert {"same", "reworded", "new", "dropped"} <= changes


@pytest.mark.tier1
def test_t1_risk_mode_post_and_get_risk_run_endpoints(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal
):
    """POST /api/themes/risk-runs creates a risk run manifest and GET /api/themes/runs/{id}/risk serves counts & results."""
    from arp.api.routers import themes as themes_router

    ensure_schema(isolated_pg_db)
    monkeypatch.setattr(themes_router, "schedule_llm_run", lambda **kw: kw["create_fn"]())
    set_principal("analyst", "alice", "Alice")

    post_res = api_client.post(
        "/api/themes/risk-runs",
        json={
            "topic": "Water scarcity",
            "search_terms": ["water scarcity", "drought"],
            "companies": [{"company_id": "c1", "name": "AquaFab"}],
        },
    )
    assert post_res.status_code == 200, post_res.text
    body = post_res.json()
    assert set(body.keys()) == {"run_id", "theme_id", "company_count"}
    assert body["company_count"] == 1
    run_id = body["run_id"]

    manifest = api_client.get(f"/api/runs/{run_id}").json()
    assert manifest["run_type"] == "theme"
    assert manifest["params"]["mode"] == "risk"
    assert manifest["params"]["topic"] == "Water scarcity"
    assert manifest["params"]["taxonomy_id"] is None

    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.append_result(
        run_id,
        {
            "company_id": "c1",
            "name": "AquaFab",
            "company_matches": [],
            "risk": {
                "company_id": "c1",
                "name": "AquaFab",
                "label": "exposed_disclosed",
                "channels": ["Operations"],
                "disclosure": {
                    "term": "water scarcity",
                    "quote": "Water scarcity threatens our fabs.",
                    "doc_id": "d1",
                    "page": 4,
                    "where": "risk_section",
                },
                "mitigation": "stated",
                "mitigation_quotes": ["Closed-loop recycling deployed."],
            },
        },
    )
    get_res = api_client.get(f"/api/themes/runs/{run_id}/risk")
    assert get_res.status_code == 200, get_res.text
    risk_body = get_res.json()
    assert risk_body["topic"] == "Water scarcity"
    assert risk_body["counts"]["exposed_disclosed"] == 1
    assert risk_body["results"][0]["label"] == "exposed_disclosed"


@pytest.mark.tier1
async def test_t1_risk_mode_assess_risk_classifies_disclosed_and_extracts_mitigations(fake_llm):
    """assess_risk classifies exposed company with term in risk section as exposed_disclosed with grounded mitigation."""
    from arp.research.risk_mode import assess_risk, build_risk_theme
    from arp.risk_view.mitigations import MitigationQuotes
    from arp.schemas.thematic import CompanyMatch

    theme = build_risk_theme("Water scarcity", ["water scarcity", "drought"])
    assert theme.kind == "risk"
    doc = make_source_doc(
        "d1",
        "c1",
        "Item 1A. Risk Factors\nProlonged water scarcity may halt fabrication lines. "
        "We invested in closed-loop water recycling systems.\nItem 1B. Unresolved Staff Comments\nNone.",
    )
    matches = [
        CompanyMatch(
            company_id="c1",
            name="AquaFab",
            activity_id=theme.activities[0].activity_id,
            activity_name=theme.activities[0].name,
            verdict="include",
            exposure_estimate="significant",
            confidence=0.9,
            adjudicator_rationale="Operational water-scarcity exposure.",
        )
    ]
    llm = fake_llm({"MitigationQuotes": [MitigationQuotes(quotes=["We invested in closed-loop water recycling systems."])]})
    assessment, _ = await assess_risk(theme, [doc], matches, llm)
    assert assessment.label == "exposed_disclosed"
    assert assessment.disclosure is not None and assessment.disclosure.where == "risk_section"
    assert assessment.mitigation == "stated"
    assert assessment.mitigation_quotes == ["We invested in closed-loop water recycling systems."]


@pytest.mark.tier1
def test_t1_risk_scorecard_water_scarcity_taxonomy_and_13_line_cli_output(
    isolated_pg_db, isolated_env, standins_dir, run_cli
):
    """tax_water_scarcity_exposed uses core_sectors and `arp golden-set theme` scores risk sets (13-line block)."""
    ensure_schema(isolated_pg_db)
    gs_root = BACKEND_ROOT / "tests" / "golden"
    matches = list(gs_root.rglob("tax_water_scarcity_exposed/v1.json"))
    assert len(matches) == 1, f"Expected tax_water_scarcity_exposed/v1.json under {gs_root}"
    doc = json.loads(matches[0].read_text(encoding="utf-8"))
    assert doc["theme"]["kind"] == "risk"
    assert all("core_isic_codes" not in a and "core_sectors" in a for a in doc["theme"]["activities"])

    empty_docs = isolated_env["documents_dir"] / "empty_risk"
    empty_docs.mkdir(parents=True, exist_ok=True)
    out_json = isolated_env["runs_dir"].parent / "water_report.json"
    res = run_cli(
        "golden-set",
        "theme",
        "--set",
        "water_scarcity_exposed",
        "--documents-dir",
        str(empty_docs),
        "--split",
        "tune",
        "--out",
        str(out_json),
    )
    assert res.exit_code == 0, res.output
    assert standins_dir.read_calls() == []
    assert "recall exposed_disclosed:" in res.output
    assert "recall exposed_undisclosed:" in res.output
    assert "label accuracy:" in res.output


@pytest.mark.tier1
def test_t1_theme_quality_endpoint_returns_4_holdout_metrics(isolated_pg_db, isolated_env, api_client, set_principal):
    """GET /api/themes/runs/{id}/quality returns exact 9-key holdout scorecard payload."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(
            run_id="r_qual_1",
            run_type="theme",
            status=JobStatus.COMPLETED,
            created_at="2026-11-01T00:00:00Z",
            company_count=5,
            params={"taxonomy_id": "tax_demo", "taxonomy_version": 2},
        )
    )
    isolated_env["scorecards_dir"].mkdir(parents=True, exist_ok=True)
    (isolated_env["scorecards_dir"] / "tax_demo_v2.json").write_text(
        json.dumps(
            {
                "set_id": "demo_set",
                "taxonomy_id": "tax_demo",
                "taxonomy_version": 2,
                "created_at": "2026-11-02T00:00:00Z",
                "splits": {
                    "holdout": {
                        "companies": 33,
                        "precision": 0.91,
                        "recall_core": 0.95,
                        "recall_peripheral": 0.80,
                        "quotes_found": 1.0,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/themes/runs/r_qual_1/quality")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "set_id": "demo_set",
        "taxonomy_id": "tax_demo",
        "taxonomy_version": 2,
        "created_at": "2026-11-02T00:00:00Z",
        "holdout_companies": 33,
        "precision": 0.91,
        "recall_core": 0.95,
        "recall_peripheral": 0.80,
        "quotes_found": 1.0,
    }


@pytest.mark.tier1
def test_t1_theme_builder_ui_bundle_and_openapi_contracts():
    """OpenAPI exposes risk-runs, risk, quality; ThemeBuilder includes Run quality, revenue badges & Risk exposure."""
    openapi = read_openapi()
    for path in ("/api/themes/risk-runs", "/api/themes/runs/{run_id}/risk", "/api/themes/runs/{run_id}/quality"):
        assert path in openapi["paths"], f"Missing {path} in openapi.json"

    tb = read_frontend_text("src/pages/ThemeBuilder.tsx")
    assert "Run quality" in tb
    assert "Not measured on a golden set yet." in tb
    assert "Risk exposure" in tb
    assert "Named as a risk" in tb
    assert "in 10 at this level" in tb


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (7 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_risk_view_no_section_and_batch_missing_file_exit_codes(isolated_env, standins_dir, monkeypatch, run_cli):
    """Document without risk section exits 0 with status='no_section'; batch with missing file exits 1 naming path."""
    monkeypatch.delenv("ARP_POSTGRES_DSN", raising=False)
    plain = isolated_env["runs_dir"].parent / "plain.txt"
    plain.write_text("General financial overview with no risk section heading.", encoding="utf-8")
    out_dir = isolated_env["runs_dir"].parent / "rv_nosec"

    res = run_cli("risk-view", "run", "--input", str(plain), "--company", "c0", "--year", "2025", "--out", str(out_dir))
    assert res.exit_code == 0, res.output
    data = json.loads((out_dir / "c0" / "2025.json").read_text(encoding="utf-8"))
    assert data["status"] == "no_section"
    assert data["risks"] == []
    assert standins_dir.read_calls() == []

    manifest = isolated_env["runs_dir"].parent / "batch.csv"
    missing_path = isolated_env["runs_dir"].parent / "does_not_exist.html"
    manifest.write_text(f"company_id,year,path\nc0,2025,{plain}\nc_miss,2025,{missing_path}\n", encoding="utf-8")
    b_res = run_cli("risk-view", "batch", "--manifest", str(manifest), "--out", str(isolated_env["runs_dir"].parent / "b_out"))
    assert b_res.exit_code == 1
    assert f"Missing file: {missing_path}" in b_res.output
    assert not (isolated_env["runs_dir"].parent / "b_out" / "c_miss").exists()


@pytest.mark.tier2
def test_t2_risk_view_golden_missing_labels_exits_1_before_llm(isolated_env, standins_dir, monkeypatch, run_cli):
    """`arp risk-view golden` exits 1 with exact stderr when labels file is missing, making 0 LLM calls."""
    monkeypatch.delenv("ARP_POSTGRES_DSN", raising=False)
    missing_labels = isolated_env["runs_dir"].parent / "missing_labels.json"
    res = run_cli("risk-view", "golden", "--documents-dir", str(isolated_env["documents_dir"]), "--labels", str(missing_labels))
    assert res.exit_code == 1
    assert f"Golden labels missing: {missing_labels}" in res.output
    assert standins_dir.read_calls() == []


@pytest.mark.tier2
def test_t2_risk_runs_post_validation_400_and_viewer_403(isolated_pg_db, api_client, set_principal):
    """POST /api/themes/risk-runs enforces viewer 403 and exact 400 validation messages."""
    ensure_schema(isolated_pg_db)
    set_principal("viewer", "vic", "Vic")
    r_vic = api_client.post(
        "/api/themes/risk-runs",
        json={"topic": "Water", "search_terms": ["water"], "companies": [{"company_id": "c1", "name": "C1"}]},
    )
    assert r_vic.status_code == 403

    set_principal("analyst", "alice", "Alice")
    r_topic = api_client.post(
        "/api/themes/risk-runs",
        json={"topic": "   ", "search_terms": ["water"], "companies": [{"company_id": "c1", "name": "C1"}]},
    )
    assert r_topic.status_code == 400 and r_topic.json()["detail"] == "Provide a topic."

    r_terms = api_client.post(
        "/api/themes/risk-runs",
        json={"topic": "Water", "search_terms": ["  "], "companies": [{"company_id": "c1", "name": "C1"}]},
    )
    assert r_terms.status_code == 400 and r_terms.json()["detail"] == "Provide at least one search term."

    r_cos = api_client.post("/api/themes/risk-runs", json={"topic": "Water", "search_terms": ["water"]})
    assert r_cos.status_code == 400 and r_cos.json()["detail"] == "Provide either `companies` or `universe_path`."


@pytest.mark.tier2
def test_t2_get_risk_returns_404_on_unknown_or_activity_run(isolated_pg_db, isolated_env, api_client, set_principal):
    """GET /api/themes/runs/{id}/risk returns 404 'Not a risk run.' for unknown or activity theme runs."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(run_id="r_act", run_type="theme", status=JobStatus.COMPLETED, created_at="2026-11-01T00:00:00Z", company_count=0, params={})
    )
    set_principal("viewer", "vic", "Vic")
    for rid in ("no_such_run", "r_act"):
        r = api_client.get(f"/api/themes/runs/{rid}/risk")
        assert r.status_code == 404
        assert r.json()["detail"] == "Not a risk run."


@pytest.mark.tier2
async def test_t2_assess_risk_boundary_whole_word_empty_docs_and_all_uncertain(fake_llm):
    """assess_risk enforces whole-word term match ('aridity' != 'arid'), empty docs -> not_assessed, all uncertain -> not_exposed."""
    from arp.research.risk_mode import assess_risk, build_risk_theme
    from arp.schemas.thematic import CompanyMatch

    theme = build_risk_theme("Arid climate", ["arid"])
    llm = fake_llm({})

    a_empty, _ = await assess_risk(theme, [], [], llm)
    assert a_empty.label == "not_assessed"

    doc_arid = make_source_doc("d1", "c1", "Item 1A. Risk Factors\nHigh aridity in the region.\nItem 1B. None.")
    inc = [
        CompanyMatch(
            company_id="c1",
            name="C1",
            activity_id=theme.activities[0].activity_id,
            activity_name=theme.activities[0].name,
            verdict="include",
            exposure_estimate="significant",
            confidence=0.9,
            adjudicator_rationale="Exposed operations.",
        )
    ]
    a_undisc, _ = await assess_risk(theme, [doc_arid], inc, llm)
    assert a_undisc.label == "exposed_undisclosed"
    assert a_undisc.disclosure is None
    assert llm.calls == []

    unc = [
        CompanyMatch(
            company_id="c1",
            name="C1",
            activity_id=theme.activities[0].activity_id,
            activity_name=theme.activities[0].name,
            verdict="uncertain",
            exposure_estimate="none",
            confidence=0.4,
            adjudicator_rationale="Insufficient evidence.",
        )
    ]
    a_not_exp, _ = await assess_risk(theme, [doc_arid], unc, llm)
    assert a_not_exp.label == "not_exposed"


@pytest.mark.tier2
def test_t2_risk_scorecard_cli_rejects_min_recall_core_and_kind_mismatches(isolated_pg_db, isolated_env, run_cli):
    """Risk set refuses --min-recall-core and activity taxonomy; activity set refuses risk taxonomy."""
    ensure_schema(isolated_pg_db)
    r1 = run_cli("golden-set", "theme", "--set", "water_scarcity_exposed", "--min-recall-core", "0.5")
    assert r1.exit_code == 1
    assert "--min-recall-core needs an activity set." in r1.output

    r2 = run_cli(
        "golden-set",
        "theme",
        "--set",
        "water_scarcity_exposed",
        "--taxonomy",
        "tax_ai_datacentre_operators",
        "--taxonomies-dir",
        str(BACKEND_ROOT / "tests" / "golden" / "exposure" / "ai_datacentre_operators" / "taxonomies"),
    )
    assert r2.exit_code == 1
    assert "is not a risk theme." in r2.output


@pytest.mark.tier2
def test_t2_theme_quality_endpoint_returns_404_when_missing_or_tune_only(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """GET /quality returns 404 'No holdout scorecard for this run.' when missing or scorecard has no holdout split."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(
            run_id="r_no_tax",
            run_type="theme",
            status=JobStatus.COMPLETED,
            created_at="2026-11-01T00:00:00Z",
            company_count=0,
            params={},
        )
    )
    store.save_manifest(
        RunManifest(
            run_id="r_tune_only",
            run_type="theme",
            status=JobStatus.COMPLETED,
            created_at="2026-11-01T00:00:00Z",
            company_count=0,
            params={"taxonomy_id": "tax_t", "taxonomy_version": 1},
        )
    )
    isolated_env["scorecards_dir"].mkdir(parents=True, exist_ok=True)
    (isolated_env["scorecards_dir"] / "tax_t_v1.json").write_text(json.dumps({"splits": {"tune": {}}}), encoding="utf-8")

    set_principal("viewer", "vic", "Vic")
    for rid in ("unknown_run", "r_no_tax", "r_tune_only"):
        r = api_client.get(f"/api/themes/runs/{rid}/quality")
        assert r.status_code == 404
        assert r.json()["detail"] == "No holdout scorecard for this run."
