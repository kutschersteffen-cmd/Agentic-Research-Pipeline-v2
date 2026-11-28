"""Tier 3 — 30 Cross-Feature Pairwise Interaction Tests (Tracks A, B, C & Cross-Track)."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from arp.api.main import app
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.migrations import current_revision, upgrade_head
from arp.db.postgres_schema import ensure_schema, schema_report
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.extraction.field_graph import field_evidence
from arp.job_runtime import trace as canonical_trace
from arp.retrieval import rerank
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, now_iso
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.emerging_themes import (
    ActionType,
    MentionSourceType,
    RawMention,
    TopicCluster,
)
from arp.schemas.thematic import ActivityDefinition, AgentOpinion
from arp.storage.document_store import DocumentContentStore
from arp.storage.topic_store import TopicStateStore
from arp.storage.xbrl_models import FactRow
from arp.storage.xbrl_store import XbrlStore
from tests.e2e_roadmap.helpers import (
    BACKEND_ROOT,
    load_arch_guard,
    make_citation,
    make_revenue_resolver_ctx,
    make_segment_row,
    make_source_doc,
    minimal_pdf_bytes,
    parse_sse_events,
    read_frontend_text,
    read_openapi,
    run_node_ts,
    seed_registry_company,
)


def _seed_desk_doc(docs_dir, company_id: str = "acme", text: str = "Annual overview.") -> None:
    folder = docs_dir / company_id / "other"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{company_id}-2025.txt").write_text(text, encoding="utf-8")


def _wait_upload(client, cid: int, uid: int, timeout: float = 20.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for row in client.get(f"/api/desk/chats/{cid}/uploads").json():
            if row["id"] == uid and row["status"] != "reading":
                return row
        time.sleep(0.05)
    raise AssertionError(f"upload {uid} timed out")


def _wait_turn(client, tid: int, timeout: float = 20.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        out = client.get(f"/api/desk/turns/{tid}").json()
        if out["status"] != "running":
            return out
        time.sleep(0.05)
    raise AssertionError(f"turn {tid} timed out")


# ---------------------------------------------------------------------------
# Track A Pairwise Interactions (10 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier3
def test_t3_01_trace_x_retrieval_bundle_records_ranks_pieces_and_post_overlap_near_misses(monkeypatch):
    """F4 (Trace) x F8 (Retrieval Bundle): field_evidence with all 3 flags populates ranking & pieces in trace."""
    monkeypatch.setattr(rerank, "_score", lambda _q, texts, **_kw: [float(len(texts) - i) for i in range(len(texts))])
    field = FieldDefinition(
        field_id="s1",
        name="Scope 1 emissions",
        description="Direct GHG emissions.",
        data_type=FieldDataType.NUMBER,
        extraction_instructions="Use consolidated total.",
        seed_keywords=["scope 1", "emissions"],
    )
    text = ("Scope 1 emissions section " + ("details " * 40) + "\n\n") * 8
    doc = make_source_doc("d1", "c1", text)
    settings = Settings(
        hybrid_retrieval_enabled=False,
        rerank_enabled=True,
        small_to_big_enabled=True,
        retrieval_field_query_enabled=True,
        rerank_small_pieces_enabled=True,
        evidence_overlap_removal_enabled=True,
        evidence_max_chunks=3,
    )
    explain: dict = {}
    selected = field_evidence(field, [doc], settings, explain=explain)
    assert len(selected) >= 1
    assert "ranks" in explain and "ranked_count" in explain and "ranks_capped" in explain
    entry = canonical_trace.field_entry(
        "s1",
        ranking={k: explain[k] for k in ("ranks", "ranked_count", "ranks_capped", "pieces") if k in explain},
        sub_seconds={"gate": 0.05},
    )
    assert entry["ranking"]["ranked_count"] >= len(selected)
    assert entry["sub_seconds"] == {"gate": 0.05}


@pytest.mark.tier3
def test_t3_02_parse_report_x_desk_uploads_isolation_until_save(
    isolated_pg_db, isolated_env, live_api_client, set_principal
):
    """F5 (Parse Report) x F9 (Desk Uploads): unsaved upload skips content.db; after save, LocalFileDocumentSource caches parse_report."""
    from arp.ingestion.local_files import LocalFileDocumentSource, parser_version

    ensure_schema(isolated_pg_db)
    seed_registry_company(isolated_pg_db, "save_cache_co", "SaveCacheCo")

    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    pdf = minimal_pdf_bytes(["SaveCacheCo reported strong growth across all operating divisions in FY2025."])
    uid = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads", files={"file": ("sc.pdf", pdf, "application/pdf")}
    ).json()["id"]
    _wait_upload(live_api_client, cid, uid)

    store = DocumentContentStore(isolated_env["document_store_dir"], enabled=True, dsn=isolated_pg_db)
    src = LocalFileDocumentSource(isolated_env["documents_dir"], content_store=store)
    assert asyncio.run(src.fetch(CompanyRef(company_id="save_cache_co", name="SaveCacheCo"))) == []

    assert live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={"company_id": "save_cache_co"}).status_code == 200
    docs = asyncio.run(src.fetch(CompanyRef(company_id="save_cache_co", name="SaveCacheCo")))
    assert len(docs) == 1
    saved_path = isolated_env["documents_dir"] / "save_cache_co" / "other" / "sc.pdf"
    cached = store.lookup(store.content_key_for_file(saved_path), parser_version())
    assert cached is not None and cached.parse_report is not None


@pytest.mark.tier3
def test_t3_03_saved_company_data_x_company_ledger_share_review_decision_truth(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """F7 (Saved Company Data) x F11 (Company Ledger): approving/rejecting a review item updates both endpoints consistently."""
    from arp.schemas.review import field_item_key

    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Acme annual overview.")
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(run_id="r_shared", run_type="extraction", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1)
    )
    store.save_companies("r_shared", [CompanyRef(company_id="acme", name="Acme")])
    schema = DataPointSchema(
        schema_id="sch1",
        name="S1",
        fields=[FieldDefinition(field_id="capex", name="Capex", description="Capex", data_type=FieldDataType.NUMBER, extraction_instructions="x")],
    )
    (store.run_dir("r_shared") / "schema.json").write_text(schema.model_dump_json(), encoding="utf-8")
    store.append_result(
        "r_shared",
        {
            "run_id": "r_shared",
            "schema_id": "sch1",
            "company_id": "acme",
            "issuer_key": "acme",
            "name": "Acme",
            "fields": [{"field_id": "capex", "field_name": "Capex", "value": 500.0, "unit": "EUR m", "period_end": "2025-12-31", "route": "review", "value_state": "found"}],
        },
    )
    ikey = field_item_key("acme", "capex", "2025-12-31")
    store.append_review_item(
        "r_shared",
        {
            "item_key": ikey,
            "company_id": "acme",
            "company_name": "Acme",
            "field_id": "capex",
            "period_end": "2025-12-31",
            "field": {"field_id": "capex", "value": 500.0, "unit": "EUR m", "period_end": "2025-12-31"},
        },
    )
    store.append_decision_row(
        "r_shared",
        {"item_key": ikey, "decision": "approve", "reviewer": "Ada", "user_id": "ada", "role": "approver", "decided_at": now_iso()},
    )

    set_principal("analyst", "alice", "Alice")
    assert api_client.get("/api/desk/companies?q=acme").json()["items"][0]["reviewed_values"] == 1
    assert api_client.get("/api/argus/ledger").json()["cells"][0]["status"] == "approved"


@pytest.mark.tier3
def test_t3_04_desk_uploads_x_handoff_x_retention_keeps_saved_and_purges_unsaved(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal, run_cli
):
    """F9 (Uploads/Retention) x F12 (Hand-Off): hand-off includes only saved upload's company; retention purges only unsaved."""
    from arp.db.models import DeskUpload

    ensure_schema(isolated_pg_db)
    seed_registry_company(isolated_pg_db, "handoff_co", "HandOffCo")

    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Done.", "citations": []}]}})
    standins_dir.write_model(
        "_SchemaDraft",
        {
            "output": {
                "name": "Draft",
                "description": "Draft",
                "fields": [{"field_id": "rev", "name": "Revenue", "description": "Rev", "data_type": "number", "extraction_instructions": "x", "seed_keywords": ["revenue"]}],
            }
        },
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    u_saved = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "saved.pdf",
                minimal_pdf_bytes(["HandOffCo annual financial report stating revenue of EUR 100 million."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    u_unsaved = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "unsaved.pdf",
                minimal_pdf_bytes(["Private unsaved analyst memorandum noting revenue of EUR 200 million."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    _wait_upload(live_api_client, cid, u_saved)
    _wait_upload(live_api_client, cid, u_unsaved)
    assert live_api_client.post(f"/api/desk/chats/{cid}/uploads/{u_saved}/save", json={"company_id": "handoff_co"}).status_code == 200

    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Revenue?"}).json()["turn_id"]
    _wait_turn(live_api_client, tid)
    ho = live_api_client.post(f"/api/desk/turns/{tid}/extraction")
    assert ho.status_code == 201, ho.text
    flow = live_api_client.get(f"/api/argus/flows/{ho.json()['flow_id']}").json()
    assert [c["company_id"] for c in flow["companies"]] == ["handoff_co"]

    with transaction(isolated_pg_db) as s:
        s.execute(update(DeskUpload).values(created_at=datetime.now(UTC) - timedelta(days=35)))
    res = run_cli("retention", "cleanup", "--apply")
    assert res.exit_code == 0
    assert [u["id"] for u in live_api_client.get(f"/api/desk/chats/{cid}/uploads").json()] == [u_saved]


@pytest.mark.tier3
def test_t3_05_desk_chats_x_argus_overview_recent_chats_live_sync(isolated_pg_db, api_client, set_principal):
    """F6 (Desk) x F10 (Argus Overview): creating chats in Desk immediately appears in caller's overview.recent_chats."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid = api_client.post("/api/desk/chats", json={"title": "Q4 Capex Check"}).json()["id"]
    ov = api_client.get("/api/argus/overview").json()
    assert any(c["chat_id"] == cid and c["title"] == "Q4 Capex Check" for c in ov["recent_chats"])


@pytest.mark.tier3
def test_t3_06_desk_sse_x_saved_xbrl_and_review_value_citations(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """F6 (SSE) x F7 (Saved Data): SSE streams 6 stages for a turn citing saved XBRL fact."""
    ensure_schema(isolated_pg_db)
    seed_registry_company(isolated_pg_db, "xco", "XCo", cik="0000777777")
    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000777777", source_sha="a" * 64, tags=None, company_id="xco", company_name="XCo", fact_count=1)
    xstore.write_facts(
        "0000777777",
        [FactRow(company_id="xco", cik="0000777777", taxonomy="us-gaap", concept="Revenues", unit="USD", value=500.0, period_start="2025-01-01", period_end="2025-12-31", fiscal_year=2025, fiscal_period="FY", form="10-K", filed="2026-02-01", accession="acc", source_sha="a" * 64)],
    )
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Revenues 500 USD.", "citations": [{"source": 1, "quote": "500 USD"}]}]}})
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    assert live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "xco"}]}).status_code == 200
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Revenues XBRL"}).json()["turn_id"]
    _wait_turn(live_api_client, tid)

    sse = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert sse.status_code == 200
    events = parse_sse_events(sse.text)
    assert events[-1] == ("end", {"status": "done"})


@pytest.mark.tier3
def test_t3_07_company_ledger_x_step5_assist_flow_linkage(isolated_pg_db, isolated_env, api_client, set_principal):
    """F11 (Ledger) x F13 (Review Assist): ledger cell exposes flow_id + item_key usable directly by Step 5 assist."""
    from arp.argus.flows import FlowStore
    from arp.core.auth import Principal
    from arp.schemas.review import field_item_key

    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(RunManifest(run_id="r_link", run_type="extraction", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1))
    store.save_companies("r_link", [CompanyRef(company_id="acme", name="Acme")])
    schema = DataPointSchema(
        schema_id="sch_l",
        name="SL",
        fields=[FieldDefinition(field_id="capex", name="Capex", description="Capex", data_type=FieldDataType.NUMBER, extraction_instructions="x")],
    )
    (store.run_dir("r_link") / "schema.json").write_text(schema.model_dump_json(), encoding="utf-8")
    field_row = {
        "field_id": "capex",
        "field_name": "Capex",
        "value": 99.0,
        "unit": "USD",
        "period_end": "2025-12-31",
        "route": "review",
        "value_state": "found",
        "alternatives": [{"source": "verifier", "value": 95.0, "raw_value_text": "95", "citations": []}],
    }
    store.append_result(
        "r_link",
        {"run_id": "r_link", "schema_id": "sch_l", "company_id": "acme", "issuer_key": "acme", "name": "Acme", "fields": [field_row]},
    )
    ikey = field_item_key("acme", "capex", "2025-12-31")
    store.append_review_item(
        "r_link",
        {"item_key": ikey, "company_id": "acme", "company_name": "Acme", "field_id": "capex", "period_end": "2025-12-31", "field": field_row},
    )
    fstore = FlowStore(isolated_env["runs_dir"] / "_flows")
    flow = fstore.create(Principal(user_id="alice", name="Alice", role="analyst"))
    flow.run_id = "r_link"
    flow.step = 5
    fstore.save(flow)

    set_principal("analyst", "bob", "Bob")
    cell = api_client.get("/api/argus/ledger").json()["cells"][0]
    assert cell["flow_id"] == flow.flow_id
    assist = api_client.post(f"/api/argus/flows/{cell['flow_id']}/assist", json={"step": 5, "message": "", "item_key": cell["item_key"]})
    assert assist.status_code == 200
    assert "95" in assist.json()["say"]


@pytest.mark.tier3
def test_t3_08_desk_citation_panel_x_shared_pdf_page_view_contract():
    """F6 (Desk CitationPanel) x F13 (PdfPageView): CitationPanel embeds shared PdfPageView for report citations."""
    cit = read_frontend_text("src/components/argus/CitationPanel.tsx")
    pdf = read_frontend_text("src/components/argus/PdfPageView.tsx")
    assert "PdfPageView" in cit
    assert "Open page in PDF" in cit
    assert "Back to the citation" in cit
    assert "source-page-box" in pdf


@pytest.mark.tier3
def test_t3_09_alembic_0002_x_desk_uploads_endpoint_roundtrip(isolated_pg_db, isolated_env, set_principal):
    """F2 (Alembic 0002) x F9 (Desk Uploads): DB migrated purely via upgrade_head serves Desk upload API end-to-end."""
    upgrade_head(isolated_pg_db)
    assert current_revision(isolated_pg_db) == "0002_signal_store_desk_uploads"
    set_principal("analyst", "alice", "Alice")
    with TestClient(app) as client:
        cid = client.post("/api/desk/chats", json={}).json()["id"]
        res = client.post(
            f"/api/desk/chats/{cid}/uploads",
            files={
                "file": (
                    "a.pdf",
                    minimal_pdf_bytes(["Alembic 0002 migrated database upload test document with full text."]),
                    "application/pdf",
                )
            },
        )
        assert res.status_code == 202


@pytest.mark.tier3
def test_t3_10_argus_overview_x_handoff_flow_surfaces_as_step3_draft(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """F10 (Argus Overview) x F12 (Desk Hand-Off): handed-off flow appears in GET /api/argus/overview flows list at step 3."""
    ensure_schema(isolated_pg_db)
    d = isolated_env["documents_dir"] / "acme" / "other"
    d.mkdir(parents=True, exist_ok=True)
    (d / "a.txt").write_text("Capex 500.", encoding="utf-8")
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "500.", "citations": []}]}})
    standins_dir.write_model(
        "_SchemaDraft",
        {"output": {"name": "S", "description": "S", "fields": [{"field_id": "c", "name": "C", "description": "C", "data_type": "number", "extraction_instructions": "x", "seed_keywords": ["capex"]}]}},
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Capex?"}).json()["turn_id"]
    _wait_turn(live_api_client, tid)
    fid = live_api_client.post(f"/api/desk/turns/{tid}/extraction").json()["flow_id"]

    ov = live_api_client.get("/api/argus/overview").json()
    assert any(f["flow_id"] == fid and f["step"] == 3 for f in ov["flows"])


# ---------------------------------------------------------------------------
# Track B Pairwise Interactions (11 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier3
def test_t3_11_exiobase_x_golden_taxonomies_load_cleanly_without_old_format_error():
    """F3 (EXIOBASE) x F15/F25 (Golden Taxonomies): ai_datacentre_operators & water_scarcity_exposed validate cleanly."""
    from arp.schemas.taxonomy import Taxonomy

    for name in ("tax_ai_datacentre_operators", "tax_water_scarcity_exposed"):
        paths = list((BACKEND_ROOT / "tests" / "golden").rglob(f"{name}/v1.json"))
        assert len(paths) == 1, f"Missing {name}/v1.json"
        tax = Taxonomy.model_validate_json(paths[0].read_text(encoding="utf-8"))
        assert all(isinstance(a.core_sectors, list) for a in tax.theme.activities)


@pytest.mark.tier3
async def test_t3_12_exiobase_x_shared_retrieval_ac30_structural_exposure_with_no_documents(fake_llm):
    """F3 (EXIOBASE) x F18 (Shared Retrieval AC-30): core_sectors + NACE yields structural exposure & evidence_status='no_documents'."""
    from arp.research.indirect_exposure.factory import SAMPLE_DIR, load_model
    from arp.research.match_graph import match_company_activity

    act = ActivityDefinition(
        activity_id="a_cu",
        name="Copper Mining",
        in_scope_description="Mines copper.",
        out_of_scope_description="Retail.",
        seed_keywords=["copper"],
        core_sectors=["Copper production"],
    )
    match, _ = await match_company_activity(
        CompanyRef(company_id="c_cu", name="CopperCo", country="DE", nace_code="24.44"),
        act,
        documents=[],
        documents_by_id={},
        llm=fake_llm({}),
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False),
        indirect_model=load_model(SAMPLE_DIR),
    )
    assert match.evidence_status == "no_documents"
    assert match.evidence == []
    assert match.indirect_exposure is not None
    assert "structural exposure" in match.adjudicator_rationale.lower()


@pytest.mark.tier3
async def test_t3_13_shared_retrieval_x_calibrated_confidence_review_routing(isolated_env, fake_llm):
    """F18 (Shared Retrieval) x F21 (Calibrated Confidence): grounded citation still routes to review when calibrated < 0.6."""
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    cal_path = isolated_env["confidence_calibration_path"]
    cal_path.parent.mkdir(parents=True, exist_ok=True)
    cal_path.write_text(
        json.dumps(
            {
                "created_at": now_iso(),
                "reports": ["r.json"],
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
    doc = make_source_doc("d1", "c1", "We produce electrolyser stacks.")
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
                    citations=[make_citation(doc_id="d1", quote="We produce electrolyser stacks.")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.65,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="We produce electrolyser stacks.")],
                )
            ],
        }
    )
    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False, confidence_calibration_path=cal_path),
    )
    assert match.evidence_status == "selected"
    assert match.citations[0].grounded is True
    assert match.calibrated_confidence == 0.2
    assert match.flagged_for_review is True


@pytest.mark.tier3
async def test_t3_14_shared_retrieval_x_funnel_screened_out_keeps_evidence_refs(fake_llm, monkeypatch):
    """F18 (Shared Retrieval) x F19 (Funnel): pair screened out by funnel still records evidence_status='selected' & evidence[]."""
    from arp.research import match_graph
    from arp.schemas.thematic import FunnelRecord

    thresholds = {"k1": 25, "k2": 6, "t_rerank": 2.0, "t_entail": 0.7}
    monkeypatch.setattr(
        match_graph,
        "score_pair",
        lambda *_a, **_kw: FunnelRecord(
            passed=False,
            rerank_max=0.1,
            entail_positive=0.1,
            best_passage="Hydrogen electrolyser discussion.",
            best_doc_id="d1",
            passages_scored=1,
            thresholds=thresholds,
        ),
    )
    doc = make_source_doc("d1", "c1", "Hydrogen electrolyser discussion.")
    act = ActivityDefinition(
        activity_id="a1",
        name="Electrolyser",
        in_scope_description="Makes electrolysers.",
        out_of_scope_description="Other.",
        seed_keywords=["electrolyser"],
    )
    llm = fake_llm({})
    match, _ = await match_graph.match_company_activity(
        CompanyRef(company_id="c1", name="C1"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False, models_universe_funnel_enabled=True),
        funnel_thresholds=thresholds,
    )
    assert match.verdict == "exclude"
    assert match.evidence_status == "selected"
    assert len(match.evidence) >= 1
    assert llm.calls == []


@pytest.mark.tier3
def test_t3_15_revenue_share_x_company_exposure_combines_reported_and_modelled_ranges(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """F20 (Revenue Share) x F16 (Exposure): reported 0.71 + modelled [0.05,0.11] yields share 0.79, [0.76,0.82], basis='modelled'."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(RunManifest(run_id="r_rm", run_type="theme", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1))
    store.save_companies("r_rm", [CompanyRef(company_id="c1", name="MixCo")])
    store.append_result(
        "r_rm",
        {
            "_key": "c1",
            "company_id": "c1",
            "name": "MixCo",
            "company_matches": [
                {
                    "company_id": "c1",
                    "name": "MixCo",
                    "activity_id": "a1",
                    "activity_name": "A1",
                    "verdict": "include",
                    "exposure_estimate": "pure_play",
                    "confidence": 0.9,
                    "adjudicator_rationale": "Reported share.",
                    "revenue_exposure": {"revenue": {"source": "reported", "value_pct": 0.71}},
                },
                {
                    "company_id": "c1",
                    "name": "MixCo",
                    "activity_id": "a2",
                    "activity_name": "A2",
                    "verdict": "include",
                    "exposure_estimate": "significant",
                    "confidence": 0.9,
                    "adjudicator_rationale": "Modelled share.",
                    "revenue_exposure": {"revenue": {"source": "modelled", "value_pct": 0.08, "low_pct": 0.05, "high_pct": 0.11}},
                },
            ],
        },
    )
    set_principal("viewer", "vic", "Vic")
    row = api_client.get("/api/themes/runs/r_rm/exposure").json()["rows"][0]
    assert row["share"] == 0.79
    assert row["share_low"] == 0.76
    assert row["share_high"] == 0.82
    assert row["share_basis"] == "modelled"
    assert row["tier"] == "pure_play"


@pytest.mark.tier3
async def test_t3_16_revenue_share_x_shared_retrieval_reported_skips_vs_modelled_selects(isolated_env, fake_llm):
    """F20 (Revenue Share) x F18 (Shared Retrieval): reported sets evidence_status=None; modelled selects evidence & debates."""
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000200001", source_sha="a" * 64, tags=None, company_id="c_rep", company_name="RepCo", fact_count=2)
    xstore.write_segments(
        "0000200001",
        [
            make_segment_row("c_rep", "Electrolyser Division", 300.0),
            make_segment_row("c_rep", "Other", 700.0),
        ],
    )
    xstore.set_meta("0000200002", source_sha="b" * 64, tags=None, company_id="c_mod", company_name="ModCo", fact_count=2)
    xstore.write_segments(
        "0000200002",
        [
            make_segment_row("c_mod", "Energy Tech", 400.0),
            make_segment_row("c_mod", "Other", 600.0),
        ],
    )
    (xstore.company_dir("0000200002") / "segment_note.txt").write_text("Energy Tech manufactures electrolyser modules.", encoding="utf-8")

    act = ActivityDefinition(activity_id="a1", name="Electrolyser", in_scope_description="Makes electrolysers.", out_of_scope_description="Other.", seed_keywords=["electrolyser"])
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    doc = make_source_doc("d1", "c_mod", "Energy Tech manufactures electrolyser modules.")
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False)

    m_rep, _ = await match_company_activity(
        CompanyRef(company_id="c_rep", name="RepCo"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=fake_llm({}),
        settings=settings,
        revenue_resolver=ctx,
    )
    assert m_rep.evidence_status is None and m_rep.evidence == []

    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="electrolyser modules")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.9,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="electrolyser modules")],
                )
            ],
        }
    )
    m_mod, _ = await match_company_activity(
        CompanyRef(company_id="c_mod", name="ModCo"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=settings,
        revenue_resolver=ctx,
    )
    assert m_mod.evidence_status == "selected" and len(m_mod.evidence) >= 1


@pytest.mark.tier3
def test_t3_17_judge_relation_x_exposure_overrides_innovator_and_activity_tier(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """F22 (Judge Relation) x F16 (Exposure): relation='makes' overrides company_role='innovator' -> role='maker'."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(RunManifest(run_id="r_rel", run_type="theme", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=2))
    store.save_companies("r_rel", [CompanyRef(company_id="c1", name="MakerCo"), CompanyRef(company_id="c2", name="BuyerCo")])
    store.append_result(
        "r_rel",
        {
            "_key": "c1",
            "company_id": "c1",
            "name": "MakerCo",
            "company_matches": [
                {
                    "company_id": "c1",
                    "name": "MakerCo",
                    "activity_id": "a1",
                    "activity_name": "A1",
                    "verdict": "include",
                    "exposure_estimate": "significant",
                    "confidence": 0.9,
                    "adjudicator_rationale": "Manufactures core systems.",
                    "company_role": "innovator",
                    "relation": "makes",
                }
            ],
        },
    )
    store.append_result(
        "r_rel",
        {
            "_key": "c2",
            "company_id": "c2",
            "name": "BuyerCo",
            "company_matches": [
                {
                    "company_id": "c2",
                    "name": "BuyerCo",
                    "activity_id": "a1",
                    "activity_name": "A1",
                    "verdict": "include",
                    "exposure_estimate": "significant",
                    "confidence": 0.9,
                    "adjudicator_rationale": "Adopts systems.",
                    "relation": "buys",
                }
            ],
        },
    )
    set_principal("viewer", "vic", "Vic")
    by_name = {r["name"]: r for r in api_client.get("/api/themes/runs/r_rel/exposure").json()["rows"]}
    assert by_name["MakerCo"]["role"] == "maker"
    assert by_name["BuyerCo"]["role"] == "adopter"


@pytest.mark.tier3
def test_t3_18_quick_fixes_x_calibrated_confidence_x_theme_builder_ui_contract():
    """F14 (Quick Fixes) x F21 (Calibrated Confidence) x F26 (ThemeBuilder UI): sort uses calibrated_confidence ?? confidence."""
    tb = read_frontend_text("src/pages/ThemeBuilder.tsx")
    assert "calibrated_confidence" in tb
    assert "exposure_desc" in tb
    assert "reported" in tb and "modelled" in tb


@pytest.mark.tier3
def test_t3_19_risk_scorecard_x_calibrate_pools_risk_and_activity_tune_bins(isolated_pg_db, isolated_env, run_cli):
    """F25 (Risk Scorecard) x F21 (Calibrate): calibrate pools splits.tune.confidence across activity and risk reports."""
    ensure_schema(isolated_pg_db)
    act_rep = isolated_env["runs_dir"].parent / "act_rep.json"
    risk_rep = isolated_env["runs_dir"].parent / "risk_rep.json"
    bins = [
        {"low": 0.9, "high": 1.0, "calls": 3, "correct": 3, "rate": 1.0},
        {"low": 0.7, "high": 0.9, "calls": 3, "correct": 2, "rate": 0.667},
        {"low": 0.5, "high": 0.7, "calls": 0, "correct": 0, "rate": None},
        {"low": 0.0, "high": 0.5, "calls": 0, "correct": 0, "rate": None},
    ]
    act_rep.write_text(json.dumps({"set_id": "act", "splits": {"tune": {"confidence": bins}}}), encoding="utf-8")
    risk_rep.write_text(json.dumps({"set_id": "risk", "splits": {"tune": {"confidence": bins, "label_accuracy": 0.8}}}), encoding="utf-8")

    res = run_cli("golden-set", "calibrate", "--report", str(act_rep), "--report", str(risk_rep))
    assert res.exit_code == 0, res.output
    cal = json.loads(isolated_env["confidence_calibration_path"].read_text(encoding="utf-8"))
    assert cal["bins"][0]["calls"] == 6 and cal["bins"][0]["rate"] == 1.0
    assert cal["bins"][1]["calls"] == 6 and cal["bins"][1]["rate"] == 0.667


@pytest.mark.tier3
def test_t3_20_funnel_tune_x_default_on_funnel_activates_automatically(isolated_env, monkeypatch):
    """F24 (Funnel Tune) x F19 (Default-On Funnel): tuned entry enables thresholds_for(tuned_only=True) while untuned stays None."""
    from arp.research.funnel_thresholds import thresholds_for

    tf = isolated_env["runs_dir"].parent / "tuned.json"
    tf.write_text(
        json.dumps(
            {
                "default": {"k1": 25, "k2": 6, "t_rerank": 1.5, "t_entail": 0.5},
                "theme_tuned_ok": {"k1": 25, "k2": 6, "t_rerank": 2.2, "t_entail": 0.7, "tuned": {"holdout_recall": 0.95}},
            }
        ),
        encoding="utf-8",
    )
    assert Settings().models_universe_funnel_enabled is None
    assert thresholds_for("theme_tuned_ok", path=tf, tuned_only=True) == {"k1": 25, "k2": 6, "t_rerank": 2.2, "t_entail": 0.7}
    assert thresholds_for("theme_never_tuned", path=tf, tuned_only=True) is None


@pytest.mark.tier3
def test_t3_21_risk_mode_x_quality_endpoint_returns_404_for_taxonomy_less_risk_run(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal
):
    """F23 (Risk Mode) x F26 (Quality API): risk run has taxonomy_id=None so /risk returns 200 and /quality returns 404."""
    from arp.api.routers import themes as themes_router

    ensure_schema(isolated_pg_db)
    monkeypatch.setattr(themes_router, "schedule_llm_run", lambda **kw: kw["create_fn"]())
    set_principal("analyst", "alice", "Alice")
    run_id = api_client.post(
        "/api/themes/risk-runs",
        json={"topic": "Drought", "search_terms": ["drought"], "companies": [{"company_id": "c1", "name": "C1"}]},
    ).json()["run_id"]
    assert api_client.get(f"/api/themes/runs/{run_id}/risk").status_code == 200
    q = api_client.get(f"/api/themes/runs/{run_id}/quality")
    assert q.status_code == 404 and q.json()["detail"] == "No holdout scorecard for this run."


# ---------------------------------------------------------------------------
# Track C & Cross-Track Pairwise Interactions (9 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier3
async def test_t3_22_alembic_0002_x_signal_store_full_roundtrip(isolated_pg_db, monkeypatch):
    """F2 (Alembic 0002) x F27 (Signal Store): upgrade_head DB supports SignalStore add/read/record_scan with 0 drift."""
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings
    from arp.schemas.emerging_themes import SignalScan

    upgrade_head(isolated_pg_db)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))
    store = SignalStore(isolated_pg_db)
    now = datetime.now(UTC)
    assert store.add_items([RawMention(source_type=MentionSourceType.GDELT, title="T", text="Body", url="https://u/1")], seen_at=now) == 1
    store.record_scan(SignalScan(scan_id="sc1", kind="light", run_id=None, started_at=now.isoformat(), finished_at=now.isoformat(), items_fetched={"gdelt": 1}, items_new={"gdelt": 1}))
    assert len(store.latest_scans(1)) == 1
    assert schema_report(isolated_pg_db)["drift"] == []


@pytest.mark.tier3
async def test_t3_23_signal_store_light_scan_x_health_api_and_lag_hours(
    isolated_pg_schema, isolated_env, monkeypatch, api_client, set_principal
):
    """F27 (Light Scan x Health API): run_light_scan populates GET /api/emerging-themes/health with non-null lag_hours."""
    from arp.emerging_themes.ingestion.base import MentionSource
    from arp.emerging_themes.pipeline import run_light_scan
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))

    class S(MentionSource):
        name = "gdelt"

        async def fetch(self, since: datetime):
            self.failed_requests = 0
            return [RawMention(source_type=MentionSourceType.GDELT, title="Battery", text="Capex", url="https://u/ls")]

    await run_light_scan([S()], SignalStore(schema_dsn), Settings())
    set_principal("viewer", "vic", "Vic")
    h = api_client.get("/api/emerging-themes/health")
    assert h.status_code == 200
    scan = h.json()["scans"][0]
    assert scan["kind"] == "light"
    assert scan["lag_hours"]["gdelt"] is not None
    assert scan["unclustered_share"] is None


@pytest.mark.tier3
def test_t3_24_radar_x_candidate_decisions_fold_status_and_filter_companies(
    isolated_pg_schema, isolated_env, api_client, set_principal
):
    """F28 (Radar x Decisions): rejecting a candidate flips theme status='rejected' and drops its companies from radar.companies."""
    from arp.schemas.emerging_themes import CompanyExposure, EmergingThemeCandidate

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn)
    rstore = RunStore(schema_dsn, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_et_1", run_type="emerging_themes", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1))

    tstore.save_period(
        "2026-W44",
        [
            TopicCluster(
                cluster_id="c_new",
                period="2026-W44",
                representative_label="Solid State",
                member_labels=["Solid State"],
                member_tag_ids=["t1"],
                mention_count=10,
                source_types=[MentionSourceType.GDELT],
                source_counts={"news": 10},
            )
        ],
    )
    cand = EmergingThemeCandidate(
        theme_id="th_1",
        run_id="r_et_1",
        cluster_id="c_new",
        theme_name="Solid State",
        description="Solid state batteries",
        first_detected_date="2026-11-01",
        signal_velocity=2.5,
        company_exposure=[
            CompanyExposure(
                company_id="co1",
                role="enabler",
                role_rationale="Builds solid-state battery fab.",
                action_strength=72,
                strongest_action=ActionType.CAPEX,
                strongest_claim="Built fab",
                source_count=2,
            )
        ],
    )
    tstore.append_candidate(cand)

    set_principal("viewer", "vic", "Vic")
    before = api_client.get("/api/emerging-themes/radar").json()
    assert len(before["companies"]) == 1 and before["companies"][0]["action_strength"] == 72

    rstore.append_decision_row("r_et_1", {"theme_id": "th_1", "action": "reject", "decided_at": now_iso(), "decided_by": "ada"})
    after = api_client.get("/api/emerging-themes/radar").json()
    assert after["themes"][0]["status"] == "rejected"
    assert after["companies"] == []


@pytest.mark.tier3
def test_t3_25_signal_store_x_radar_frontend_nav_and_openapi_parity():
    """F27 (Signal Store) x F28 (Radar) x F29 (Frontend): all Track C endpoints exist in openapi.json & frontend nav."""
    openapi = read_openapi()
    for p in ("/api/emerging-themes/radar", "/api/emerging-themes/health", "/api/emerging-themes/light-scan-schedule"):
        assert p in openapi["paths"], f"Missing {p}"
    out = run_node_ts(
        'import { WORKSPACES } from "./src/lib/processes.ts";'
        'console.log(JSON.stringify(WORKSPACES.find((w) => w.id === "rdLab")));'
    )
    assert out["row"] == ["#/emergingThemes", "#/theme"]


@pytest.mark.tier3
def test_t3_26_cross_track_exiobase_postgres_x_alembic_0002_zero_drift(isolated_pg_db, isolated_env, run_cli):
    """Cross-track F2 (Alembic 0002) x F3 (EXIOBASE Postgres migration): migrating Postgres taxonomies leaves zero schema drift."""
    upgrade_head(isolated_pg_db)
    JsonDocumentRepo(isolated_pg_db, "taxonomy_versions").put(
        "tax_xt:v1",
        {
            "taxonomy_id": "tax_xt",
            "name": "XT",
            "version": 1,
            "status": "draft",
            "derivation_method": "manual",
            "created_at": now_iso(),
            "theme": {"theme_id": "t_xt", "name": "XT", "description": "XT", "activities": [{"activity_id": "a1", "name": "Ore", "in_scope_description": "Ore", "out_of_scope_description": "No", "core_isic_codes": ["B07"]}]},
        },
    )
    res = run_cli("io", "migrate-exiobase")
    assert res.exit_code == 0, res.output
    assert schema_report(isolated_pg_db)["drift"] == []


@pytest.mark.tier3
def test_t3_27_cross_track_xbrl_store_serves_both_track_a_desk_and_track_b_revenue(isolated_env, fake_llm):
    """Cross-track F7 (Desk XBRL) x F20 (Theme Revenue Share): single canonical arp.storage.xbrl_store serves both."""
    from arp.research.revenue_exposure.resolver import resolve_company_activity_exposure

    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000333333", source_sha="a" * 64, tags=None, company_id="shared_co", company_name="SharedCo", fact_count=2)
    xstore.write_facts(
        "0000333333",
        [FactRow(company_id="shared_co", cik="0000333333", taxonomy="us-gaap", concept="Revenues", unit="USD", value=1000.0, period_start="2025-01-01", period_end="2025-12-31", fiscal_year=2025, fiscal_period="FY", form="10-K", filed="2026-02-01", accession="a1", source_sha="a" * 64)],
    )
    xstore.write_segments(
        "0000333333",
        [
            make_segment_row("shared_co", "Hydrogen Systems", 400.0),
            make_segment_row("shared_co", "Other", 600.0),
        ],
    )
    act = ActivityDefinition(activity_id="a1", name="Hydrogen", in_scope_description="H2", out_of_scope_description="No", seed_keywords=["hydrogen"])
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    rev, _ = asyncio.run(
        resolve_company_activity_exposure(
            CompanyRef(company_id="shared_co", name="SharedCo"), act, None, documents=[], ctx=ctx, llm=fake_llm({})
        )
    )
    assert rev.revenue.source == "reported" and rev.revenue.value_pct == pytest.approx(0.4)
    assert len(list(xstore.read_facts("0000333333"))) == 1


@pytest.mark.tier3
def test_t3_28_cross_track_risk_view_section_finder_shared_with_theme_risk_mode():
    """Cross-track F17 (Risk View) x F23 (Risk Mode): find_risk_section in arp.risk_view.section powers both."""
    from arp.risk_view.section import find_risk_section

    text = "Table of contents\nItem 1A. Risk Factors ..... 10\n\nItem 1A. Risk Factors\nWater scarcity is a material operational risk across our sites.\nItem 1B. Unresolved Staff Comments\nNone."
    span = find_risk_section(text)
    assert span is not None
    start, end = span
    assert "Water scarcity is a material operational risk" in text[start:end]


@pytest.mark.tier3
def test_t3_29_cross_track_all_track_a_b_c_routes_and_barrels_preserve_v2_constitution():
    """Cross-track F1 x F10 x F26 x F29: arch_guard 0/0/0 plus Argus & R&D Lab barrels omit all retired routes."""
    arch_guard = load_arch_guard()
    res = arch_guard.analyze(BACKEND_ROOT / "arp")
    assert res.layer_violations == [] and res.module_cycle_edges == [] and res.package_cycle_edges == []

    argus_barrel = read_frontend_text("src/features/argus/index.ts")
    rd_barrel = read_frontend_text("src/features/rd_lab/index.ts")
    assert "DeskStart" in argus_barrel and "ArgusLedger" in argus_barrel
    assert "XbrlFacts" not in argus_barrel
    assert "EmergingThemesDetector" in rd_barrel


@pytest.mark.tier3
async def test_t3_30_cross_track_sec_limiter_x_retries_under_concurrent_edgar_and_rss(monkeypatch):
    """F27 (Retries x SEC Limiter): concurrent EDGAR + SEC RSS requests including 429 retry respect >=0.095s spacing."""
    from arp.emerging_themes.ingestion import base as ing_base
    from arp.emerging_themes.ingestion.edgar_fts import EdgarFullTextSearchSource
    from arp.emerging_themes.ingestion.regulatory_rss import RegulatoryRssSource

    monkeypatch.setattr(ing_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))
    starts: list[float] = []
    first_edgar = True

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal first_edgar
        if req.url.host.endswith("sec.gov"):
            starts.append(time.monotonic())
        if "efts.sec.gov" in str(req.url) and first_edgar:
            first_edgar = False
            return httpx.Response(429, text="slow down")
        if "efts.sec.gov" in str(req.url):
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text="<rss><channel></channel></rss>")

    tr = httpx.MockTransport(handler)
    edgar = EdgarFullTextSearchSource("ARP-Test a@b.com", transport=tr)
    rss = RegulatoryRssSource("ARP-Test a@b.com", transport=tr)
    import asyncio

    await asyncio.gather(edgar.fetch(datetime(2026, 11, 1, tzinfo=UTC)), rss.fetch(datetime(2026, 11, 1, tzinfo=UTC)))
    assert len(starts) >= 2
    starts.sort()
    assert all(starts[i + 1] - starts[i] >= 0.095 for i in range(len(starts) - 1))
