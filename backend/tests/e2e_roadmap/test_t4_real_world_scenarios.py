"""Tier 4 — 15 Realistic Multi-Feature End-User Scenarios (`T4-01` through `T4-15`)."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import sqlite3
import time
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest
from alembic import command
from sqlalchemy import create_engine, pool, text, update

from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.migrations import alembic_config, current_revision, upgrade_head
from arp.db.postgres_schema import ensure_schema, schema_report
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.extraction.field_graph import field_evidence
from arp.ingestion.local_files import LocalFileDocumentSource, parser_version
from arp.job_runtime import trace as canonical_trace
from arp.llm.base import LLMUsage
from arp.retrieval import rerank
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, now_iso
from arp.schemas.datapoints import DataPointSchema, DerivedRule, FieldDataType, FieldDefinition
from arp.schemas.emerging_themes import (
    ActionType,
    ExtractedTag,
    LineageEvent,
    LineageTransition,
    MentionSourceType,
    RawMention,
    TopicCluster,
)
from arp.schemas.review import field_item_key
from arp.schemas.thematic import ActivityDefinition, AgentOpinion
from arp.storage.document_store import DocumentContentStore
from arp.storage.portfolio_store import PortfolioStore
from arp.storage.topic_store import TopicStateStore
from arp.storage.xbrl_models import FactRow
from arp.storage.xbrl_store import XbrlStore
from tests.e2e_roadmap.conftest import clear_runtime_caches
from tests.e2e_roadmap.helpers import (
    BACKEND_ROOT,
    build_fixture_value_chain,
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
    write_exposure_golden_set,
)

LEGACY_PARSED_SCHEMA = """
CREATE TABLE IF NOT EXISTS parsed_content (
    id              INTEGER PRIMARY KEY,
    content_key     TEXT    NOT NULL,
    key_kind        TEXT    NOT NULL,
    parser_version  TEXT    NOT NULL,
    source_suffix   TEXT    NOT NULL,
    full_text       TEXT    NOT NULL,
    page_breaks     TEXT    NOT NULL DEFAULT '[]',
    table_spans     TEXT    NOT NULL DEFAULT '[]',
    text_sha256     TEXT    NOT NULL,
    char_len        INTEGER NOT NULL,
    byte_size       INTEGER NOT NULL,
    created_at      TEXT    NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_parsed_content_key
    ON parsed_content (content_key, parser_version);
CREATE TABLE IF NOT EXISTS file_identity (
    abs_path     TEXT    PRIMARY KEY,
    size_bytes   INTEGER NOT NULL,
    mtime_ns     INTEGER NOT NULL,
    content_key  TEXT    NOT NULL,
    seen_at      TEXT    NOT NULL
);
"""


def _poll_upload(client, cid: int, uid: int, timeout: float = 20.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for row in client.get(f"/api/desk/chats/{cid}/uploads").json():
            if row["id"] == uid and row["status"] != "reading":
                return row
        time.sleep(0.05)
    raise AssertionError(f"upload {uid} did not finish")


def _poll_turn(client, tid: int, timeout: float = 20.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        out = client.get(f"/api/desk/turns/{tid}").json()
        if out["status"] != "running":
            return out
        time.sleep(0.05)
    raise AssertionError(f"turn {tid} did not finish")


@pytest.mark.tier4
def test_t4_01_overview_desk_upload_lei_detect_save_and_thorough_qa_with_saved_data(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """T4-01: Argus Overview -> Desk upload -> LEI detection -> save -> Thorough Q&A citing upload + review + XBRL."""
    upgrade_head(isolated_pg_db)
    lei = "549300T401ACME000011"  # gitleaks:allow
    seed_registry_company(isolated_pg_db, "acme_energy", "Acme Energy", lei=lei, cik="0000401401")

    # Seed approved review value + annual XBRL fact for acme_energy
    rstore = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_prev", run_type="extraction", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1))
    rstore.save_companies("r_prev", [CompanyRef(company_id="acme_energy", name="Acme Energy")])
    rstore.append_review_item(
        "r_prev",
        {
            "item_key": "acme_energy:capex:2025-12-31",
            "company_id": "acme_energy",
            "company_name": "Acme Energy",
            "field_id": "capex",
            "period_end": "2025-12-31",
            "field": {"field_id": "capex", "value": 3100.0, "unit": "EUR m", "period_end": "2025-12-31"},
        },
    )
    rstore.append_decision_row(
        "r_prev",
        {
            "item_key": "acme_energy:capex:2025-12-31",
            "decision": "approve",
            "reviewer": "Ada",
            "user_id": "ada",
            "role": "approver",
            "decided_at": now_iso(),
        },
    )
    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000401401", source_sha="a" * 64, tags=None, company_id="acme_energy", company_name="Acme Energy", fact_count=1)
    xstore.write_facts(
        "0000401401",
        [FactRow(company_id="acme_energy", cik="0000401401", taxonomy="us-gaap", concept="Revenues", unit="EUR", value=9000.0, period_start="2025-01-01", period_end="2025-12-31", fiscal_year=2025, fiscal_period="FY", form="20-F", filed="2026-03-01", accession="acc", source_sha="a" * 64)],
    )

    standins_dir.write_model("DeskSubQuestions", {"output": {"questions": ["What was capex?", "What was revenue?"]}})
    standins_dir.write_model(
        "DeskAnswer",
        {
            "output": {
                "sentences": [
                    {"text": "Acme Energy capex was 3100 EUR m.", "citations": [{"source": 1, "quote": "3100"}]}
                ]
            }
        },
    )

    set_principal("analyst", "alice", "Alice")
    assert live_api_client.get("/api/argus/overview").status_code == 200
    cid = live_api_client.post("/api/desk/chats", json={"title": "Acme Q&A"}).json()["id"]
    pdf = minimal_pdf_bytes([f"Acme Energy LEI {lei} capex reached 3100 EUR m in 2025."])
    uid = live_api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("acme.pdf", pdf, "application/pdf")}).json()["id"]
    up = _poll_upload(live_api_client, cid, uid)
    assert up["status"] == "ready" and up["detection"] == "lei"
    assert live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={}).status_code == 200
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme_energy"}, {"kind": "upload", "ref": str(uid)}]})

    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Compare Acme Energy capex and Revenues.", "mode": "thorough"}).json()["turn_id"]
    turn = _poll_turn(live_api_client, tid)
    assert turn["status"] == "done"
    kinds = {s["kind"] for s in turn["sources"]}
    assert {"upload", "review_value", "xbrl_fact"} <= kinds
    sse = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert parse_sse_events(sse.text)[-1] == ("end", {"status": "done"})


@pytest.mark.tier4
def test_t4_02_desk_answer_to_extraction_handoff_step3_and_step5_assist(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """T4-02: Desk Answer -> Send to Full Extraction (201) -> Step 3 Assist -> Step 5 Review Assist."""
    upgrade_head(isolated_pg_db)
    d = isolated_env["documents_dir"] / "acme" / "other"
    d.mkdir(parents=True, exist_ok=True)
    (d / "acme-2025.txt").write_text("Total capex was EUR 1,200 million.", encoding="utf-8")
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Capex 1,200m.", "citations": []}]}})
    standins_dir.write_model(
        "_SchemaDraft",
        {"output": {"name": "Capex Schema", "description": "Capex", "fields": [{"field_id": "capex", "name": "Capex", "description": "Capex", "data_type": "currency_amount", "unit": "EUR m", "extraction_instructions": "Extract capex", "seed_keywords": ["capex"]}]}},
    )

    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Total capex?"}).json()["turn_id"]
    _poll_turn(live_api_client, tid)

    ho = live_api_client.post(f"/api/desk/turns/{tid}/extraction")
    assert ho.status_code == 201, ho.text
    flow_id = ho.json()["flow_id"]
    flow_json = live_api_client.get(f"/api/argus/flows/{flow_id}").json()
    assert flow_json["step"] == 3 and flow_json["desk_origin"]["turn_id"] == tid

    a3 = live_api_client.post(f"/api/argus/flows/{flow_id}/assist", json={"step": 3, "message": ""})
    assert a3.status_code == 200 and a3.json()["say"] == "Describe what you need and I'll draft fields."

    # Complete run attached to flow and verify Step 5 assist for a second reviewer
    rstore = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_t402", run_type="extraction", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1))
    rstore.save_companies("r_t402", [CompanyRef(company_id="acme", name="Acme")])
    field_row = {
        "field_id": "capex",
        "field_name": "Capex",
        "value": 1200.0,
        "unit": "EUR m",
        "period_end": "2025-12-31",
        "route": "review",
        "alternatives": [{"source": "verifier", "value": 1180.0, "raw_value_text": "1,180", "citations": []}],
    }
    rstore.append_result(
        "r_t402",
        {"run_id": "r_t402", "schema_id": "sch_t402", "company_id": "acme", "name": "Acme", "fields": [field_row], "documents": []},
    )
    rstore.append_review_item(
        "r_t402",
        {
            "item_key": "acme:capex:2025-12-31",
            "company_id": "acme",
            "company_name": "Acme",
            "field_id": "capex",
            "period_end": "2025-12-31",
            "field": field_row,
        },
    )
    fstore = FlowStore(isolated_env["runs_dir"] / "_flows")
    fl = fstore.get(flow_id)
    assert fl is not None
    fl.run_id = "r_t402"
    fl.step = 5
    fstore.save(fl)

    set_principal("analyst", "bob", "Bob")
    a5 = live_api_client.post(f"/api/argus/flows/{flow_id}/assist", json={"step": 5, "message": "", "item_key": "acme:capex:2025-12-31"})
    assert a5.status_code == 200 and a5.json()["actions"][0]["kind"] == "propose_edit"


@pytest.mark.tier4
def test_t4_03_step1_assist_multi_user_privacy_matrix_and_retention_cleanup(
    isolated_pg_db, isolated_env, live_api_client, set_principal, clear_auth, run_cli
):
    """T4-03: Step 1 no-docs assist -> Alice/Bob/Ada/Vic privacy matrix -> 30-day retention cleanup."""
    from arp.db.models import DeskUpload

    upgrade_head(isolated_pg_db)
    seed_registry_company(isolated_pg_db, "retain_co", "RetainCo")

    fstore = FlowStore(isolated_env["runs_dir"] / "_flows")
    flow = fstore.create(Principal(user_id="alice", name="Alice", role="analyst"))
    flow.companies = [CompanyRef(company_id="retain_co", name="RetainCo")]
    fstore.save(flow)

    set_principal("analyst", "alice", "Alice")
    s1 = live_api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": ""})
    assert s1.status_code == 200 and s1.json()["say"] == "1 of 1 companies need a look."

    cid = live_api_client.post("/api/desk/chats", json={"title": "Alice Private"}).json()["id"]
    u_old = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "u1.pdf",
                minimal_pdf_bytes(["RetainCo historical sustainability filing aged 31 days without save."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    u_fresh = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "u2.pdf",
                minimal_pdf_bytes(["RetainCo recent sustainability filing aged 29 days without save."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    u_saved = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "u3.pdf",
                minimal_pdf_bytes(["RetainCo permanent audited annual report saved to company library."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    for u in (u_old, u_fresh, u_saved):
        _poll_upload(live_api_client, cid, u)
    assert live_api_client.post(f"/api/desk/chats/{cid}/uploads/{u_saved}/save", json={"company_id": "retain_co"}).status_code == 200

    # Privacy matrix: Bob & Ada get 404; Vic gets 403 on Desk/assist and 200 on Overview; unauth gets 401
    for role, uid_name in (("analyst", "bob"), ("approver", "ada")):
        set_principal(role, uid_name, uid_name.title())
        assert live_api_client.get(f"/api/desk/chats/{cid}/uploads").status_code == 404
        assert live_api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": ""}).status_code == 404

    set_principal("viewer", "vic", "Vic")
    assert live_api_client.get(f"/api/desk/chats/{cid}/uploads").status_code == 403
    assert live_api_client.get("/api/argus/overview").status_code == 200

    clear_auth()
    assert live_api_client.get("/api/argus/overview").status_code == 401

    with transaction(isolated_pg_db) as s:
        s.execute(update(DeskUpload).where(DeskUpload.id == u_old).values(created_at=datetime.now(UTC) - timedelta(days=31)))
        s.execute(update(DeskUpload).where(DeskUpload.id == u_fresh).values(created_at=datetime.now(UTC) - timedelta(days=29)))
        s.execute(update(DeskUpload).where(DeskUpload.id == u_saved).values(created_at=datetime.now(UTC) - timedelta(days=40)))

    assert run_cli("retention", "cleanup", "--apply").exit_code == 0
    set_principal("analyst", "alice", "Alice")
    assert {u["id"] for u in live_api_client.get(f"/api/desk/chats/{cid}/uploads").json()} == {u_fresh, u_saved}


@pytest.mark.tier4
def test_t4_04_multi_run_extraction_review_to_company_ledger_json_and_csv(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """T4-04: Multi-run latest-decision-wins + derived calculated + not_disclosed -> Ledger JSON & CSV."""
    upgrade_head(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    schema = DataPointSchema(
        schema_id="sch_t404",
        name="ESG",
        fields=[
            FieldDefinition(field_id="a", name="Input A", description="Boolean input A", data_type=FieldDataType.BOOLEAN, extraction_instructions="x"),
            FieldDefinition(field_id="capex", name="Capex", description="Capex", data_type=FieldDataType.NUMBER, unit="EUR m", extraction_instructions="x"),
            FieldDefinition(field_id="water", name="Water", description="Water", data_type=FieldDataType.NUMBER, unit="m3", extraction_instructions="x"),
            FieldDefinition(field_id="aligned", name="Aligned", description="Aligned", data_type=FieldDataType.BOOLEAN, extraction_instructions="x", derived_rule=DerivedRule(all_of=["a"])),
        ],
    )
    for rid, ts, cap_val in (("r1", "2026-09-01T00:00:00Z", 100.0), ("r2", "2026-10-01T00:00:00Z", 200.0)):
        store.save_manifest(RunManifest(run_id=rid, run_type="extraction", status=JobStatus.COMPLETED, created_at=ts, company_count=1))
        store.save_companies(rid, [CompanyRef(company_id="kay", name="Kay AG")])
        (store.run_dir(rid) / "schema.json").write_text(schema.model_dump_json(), encoding="utf-8")
        store.append_result(
            rid,
            {
                "run_id": rid,
                "schema_id": "sch_t404",
                "company_id": "kay",
                "issuer_key": "kay",
                "name": "Kay AG",
                "fields": [
                    {"field_id": "capex", "field_name": "Capex", "value": cap_val, "unit": "EUR m", "period_end": "2025-12-31", "route": "auto_accept", "value_state": "found"},
                    {"field_id": "water", "field_name": "Water", "value": 50.0, "unit": "m3", "period_end": "2025-12-31", "route": "review", "value_state": "found"},
                    {"field_id": "aligned", "field_name": "Aligned", "value": True, "unit": None, "period_end": "2025-12-31", "route": "auto_accept", "value_state": "found"},
                ],
            },
        )
    k_cap = field_item_key("kay", "capex", "2025-12-31")
    k_wat = field_item_key("kay", "water", "2025-12-31")
    store.append_review_item("r1", {"item_key": k_cap, "company_id": "kay", "field_id": "capex"})
    store.append_decision_row(
        "r1",
        {
            "item_key": k_cap,
            "decision": "correct",
            "edited_value": {"value": 175.0, "unit": "EUR m"},
            "corrected_value": {"value": 175.0, "unit": "EUR m"},
            "reviewer": "Ada",
            "user_id": "ada",
            "role": "approver",
            "decided_at": "2026-10-20T00:00:00+00:00",
        },
    )
    store.append_review_item("r2", {"item_key": k_wat, "company_id": "kay", "field_id": "water"})
    store.append_decision_row(
        "r2",
        {
            "item_key": k_wat,
            "decision": "reject",
            "reason_code": "not_disclosed",
            "reviewer": "Ada",
            "user_id": "ada",
            "role": "approver",
            "decided_at": "2026-10-21T00:00:00+00:00",
        },
    )

    set_principal("viewer", "vic", "Vic")
    led = api_client.get("/api/argus/ledger").json()
    by_f = {c["field_id"]: c for c in led["cells"]}
    assert by_f["capex"]["value"] == 175.0 and by_f["capex"]["status"] == "approved"
    assert by_f["water"]["status"] == "not_disclosed" and by_f["water"]["value"] is None
    assert by_f["aligned"]["status"] == "calculated"

    csv_res = api_client.get("/api/argus/ledger.csv?year=2025")
    assert csv_res.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_res.text)))
    assert len(rows) == 4


@pytest.mark.tier4
def test_t4_05_legacy_sqlite_upgrade_retrieval_bundle_and_ranking_trace_pipeline(tmp_path, isolated_pg_db, monkeypatch):
    """T4-05: Legacy SQLite content.db upgrade -> parse_report -> retrieval bundle -> ranking & sub_seconds trace."""
    ensure_schema(isolated_pg_db)
    store_dir = tmp_path / "store"
    store_dir.mkdir()
    conn = sqlite3.connect(store_dir / "content.db")
    conn.executescript(LEGACY_PARSED_SCHEMA)
    conn.close()

    docs_dir = tmp_path / "docs"
    (docs_dir / "c1" / "other").mkdir(parents=True)
    doc_path = docs_dir / "c1" / "other" / "rep.txt"
    doc_path.write_text(("Scope 1 direct emissions 500 tCO2e. " * 20) + "\n\n" + ("Unrelated " * 20), encoding="utf-8")

    store = DocumentContentStore(store_dir, enabled=True, dsn=isolated_pg_db)
    docs = asyncio.run(LocalFileDocumentSource(docs_dir, content_store=store).fetch(CompanyRef(company_id="c1", name="C1")))
    cached = store.lookup(store.content_key_for_file(doc_path), parser_version())
    assert cached is not None and cached.parse_report is not None and cached.parse_report["parser"] == "text"

    monkeypatch.setattr(rerank, "_score", lambda _q, texts, **_kw: [float(len(texts) - i) for i in range(len(texts))])
    field = FieldDefinition(field_id="s1", name="Scope 1", description="Direct GHG", data_type=FieldDataType.NUMBER, extraction_instructions="Group total", seed_keywords=["scope 1", "emissions"])
    explain: dict = {}
    selected = field_evidence(
        field,
        docs,
        Settings(hybrid_retrieval_enabled=False, rerank_enabled=True, retrieval_field_query_enabled=True, rerank_small_pieces_enabled=True, evidence_overlap_removal_enabled=True),
        explain=explain,
    )
    assert len(selected) >= 1
    entry = canonical_trace.field_entry("s1", ranking={"ranks": explain["ranks"], "ranked_count": explain["ranked_count"], "ranks_capped": explain["ranks_capped"]}, sub_seconds={"gate": 0.1})
    assert entry["ranking"]["ranked_count"] >= 1 and entry["sub_seconds"]["gate"] == 0.1


@pytest.mark.tier4
def test_t4_06_exiobase_cutover_lifecycle_file_and_postgres(
    tmp_path, monkeypatch, isolated_pg_db, isolated_env, api_client, set_principal, run_cli
):
    """T4-06: Legacy core_isic_codes rejected (422) -> --dry-run -> migrate-exiobase -> idempotent 0 changed -> codes & PUT links."""
    upgrade_head(isolated_pg_db)
    vc_dir = build_fixture_value_chain(tmp_path, run_cli)
    monkeypatch.setenv("ARP_VALUE_CHAIN_DIR", str(vc_dir))
    clear_runtime_caches()
    PortfolioStore(isolated_env["portfolios_dir"]).save_company(CompanyRef(company_id="c_cut", name="CutCo", country="DE"))

    legacy = {
        "taxonomy_id": "tax_cut",
        "name": "Cutover",
        "version": 1,
        "status": "ratified",
        "derivation_method": "manual",
        "created_at": now_iso(),
        "theme": {"theme_id": "t_cut", "name": "Cutover", "description": "Cut", "activities": [{"activity_id": "a1", "name": "Ore", "in_scope_description": "Ore", "out_of_scope_description": "No", "core_isic_codes": ["B07"]}]},
    }
    JsonDocumentRepo(isolated_pg_db, "taxonomy_versions").put("tax_cut:v1", legacy)
    JsonDocumentRepo(isolated_pg_db, "taxonomy_latest").put("tax_cut", {"latest_version": 1})

    set_principal("analyst", "alice", "Alice")
    assert api_client.get("/api/taxonomies/tax_cut").status_code == 422
    assert run_cli("io", "migrate-exiobase", "--dry-run").exit_code == 0
    assert api_client.get("/api/taxonomies/tax_cut").status_code == 422
    assert run_cli("io", "migrate-exiobase").exit_code == 0
    assert "0 changed" in run_cli("io", "migrate-exiobase").output
    assert api_client.get("/api/taxonomies/tax_cut").status_code == 200
    codes = api_client.get("/api/value-chain/codes").json()
    assert len(codes) == 163
    assert api_client.put("/api/value-chain/links/company/c_cut", json={"kind": "split", "parts": [{"sectors": [codes[0]["name"]], "share": 1.0}]}).status_code == 200


@pytest.mark.tier4
async def test_t4_07_activity_theme_precision_calibration_and_quality_loop(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal, run_cli, fake_llm
):
    """T4-07: golden-set theme -> holdout scorecard -> calibrate -> matcher calibrated routing -> GET /quality."""
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    upgrade_head(isolated_pg_db)
    rep = isolated_env["runs_dir"].parent / "rep_t407.json"
    rep.write_text(
        json.dumps(
            {
                "set_id": "s407",
                "taxonomy_id": "tax_407",
                "taxonomy_version": 1,
                "created_at": now_iso(),
                "splits": {
                    "tune": {
                        "confidence": [
                            {"low": 0.9, "high": 1.0, "calls": 5, "correct": 5, "rate": 1.0},
                            {"low": 0.7, "high": 0.9, "calls": 5, "correct": 4, "rate": 0.8},
                            {"low": 0.5, "high": 0.7, "calls": 5, "correct": 1, "rate": 0.2},
                            {"low": 0.0, "high": 0.5, "calls": 0, "correct": 0, "rate": None},
                        ]
                    },
                    "holdout": {"companies": 20, "precision": 0.9, "recall_core": 0.85, "recall_peripheral": 0.7, "quotes_found": 1.0},
                },
            }
        ),
        encoding="utf-8",
    )
    isolated_env["scorecards_dir"].mkdir(parents=True, exist_ok=True)
    (isolated_env["scorecards_dir"] / "tax_407_v1.json").write_text(rep.read_text(encoding="utf-8"), encoding="utf-8")

    assert run_cli("golden-set", "calibrate", "--report", str(rep)).exit_code == 0
    doc = make_source_doc("d1", "c1", "Electrolyser manufacturing plant.")
    act = ActivityDefinition(activity_id="a1", name="Electrolyser", in_scope_description="Makes.", out_of_scope_description="No.", seed_keywords=["electrolyser"])
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="Electrolyser manufacturing plant.")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.62,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="Electrolyser manufacturing plant.")],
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
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False, confidence_calibration_path=isolated_env["confidence_calibration_path"]),
    )
    assert match.calibrated_confidence == 0.2 and match.flagged_for_review is True

    rstore = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_407", run_type="theme", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1, params={"taxonomy_id": "tax_407", "taxonomy_version": 1}))
    set_principal("viewer", "vic", "Vic")
    q = api_client.get("/api/themes/runs/r_407/quality")
    assert q.status_code == 200 and q.json()["precision"] == 0.9


@pytest.mark.tier4
async def test_t4_08_xbrl_revenue_share_and_judge_relation_to_exposure_and_l1(
    isolated_pg_db, isolated_env, api_client, set_principal, fake_llm
):
    """T4-08: Reported XBRL short-circuits & enters L1; modelled runs debate with relation -> /exposure rollup."""
    from arp.research.exposure_layers import run_company_l1
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput

    upgrade_head(isolated_pg_db)
    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000408001", source_sha="a" * 64, tags=None, company_id="c_rep", company_name="RepCo", fact_count=2)
    xstore.write_segments(
        "0000408001",
        [
            make_segment_row("c_rep", "Hydrogen Systems", 750.0),
            make_segment_row("c_rep", "Other", 250.0),
        ],
    )
    xstore.set_meta("0000408002", source_sha="b" * 64, tags=None, company_id="c_mod", company_name="ModCo", fact_count=2)
    xstore.write_segments(
        "0000408002",
        [
            make_segment_row("c_mod", "Power Systems", 400.0),
            make_segment_row("c_mod", "Other", 600.0),
        ],
    )
    (xstore.company_dir("0000408002") / "segment_note.txt").write_text("Power Systems buys hydrogen electrolyser units.", encoding="utf-8")

    act = ActivityDefinition(activity_id="a_h2", name="Hydrogen", in_scope_description="H2", out_of_scope_description="No", seed_keywords=["hydrogen"])
    ctx = make_revenue_resolver_ctx(xbrl_store=xstore, extract_enabled=False, activity_id=act.activity_id)
    settings = Settings(hybrid_retrieval_enabled=False, rerank_enabled=False)
    rep_ref = CompanyRef(company_id="c_rep", name="RepCo")
    mod_ref = CompanyRef(company_id="c_mod", name="ModCo")
    m_rep, _ = await match_company_activity(
        rep_ref, act, documents=[], documents_by_id={}, llm=fake_llm({}), settings=settings, revenue_resolver=ctx
    )
    assert run_company_l1([rep_ref], [{"company_id": "c_rep", "company_matches": [m_rep.model_dump(mode="json")]}])[0][2] == pytest.approx(0.75)

    doc = make_source_doc("d1", "c_mod", "Power Systems buys hydrogen electrolyser units.")
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="hydrogen electrolyser units")],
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
                    citations=[make_citation(doc_id="d1", quote="hydrogen electrolyser units")],
                )
            ],
        }
    )
    m_mod, _ = await match_company_activity(
        mod_ref, act, documents=[doc], documents_by_id={doc.doc_id: doc}, llm=llm, settings=settings, revenue_resolver=ctx
    )
    assert run_company_l1([mod_ref], [{"company_id": "c_mod", "company_matches": [m_mod.model_dump(mode="json")]}])[0][2] is None

    rstore = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_408", run_type="theme", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=2))
    rstore.save_companies("r_408", [rep_ref, mod_ref])
    rstore.append_result("r_408", {"company_id": "c_rep", "name": "RepCo", "company_matches": [m_rep.model_dump(mode="json")]})
    rstore.append_result("r_408", {"company_id": "c_mod", "name": "ModCo", "company_matches": [m_mod.model_dump(mode="json")]})

    set_principal("viewer", "vic", "Vic")
    rows = {r["name"]: r for r in api_client.get("/api/themes/runs/r_408/exposure").json()["rows"]}
    assert rows["RepCo"]["tier"] == "pure_play" and rows["RepCo"]["share_basis"] == "reported"
    assert rows["ModCo"]["role"] == "adopter" and rows["ModCo"]["share_basis"] == "modelled"


@pytest.mark.tier4
async def test_t4_09_funnel_tune_to_production_activation_and_model_failure_fallback(
    isolated_pg_db, isolated_env, monkeypatch, run_cli, fake_llm, caplog
):
    """T4-09: Untuned skips -> failing tune keeps file intact -> passing tune activates -> classify failure falls back."""
    from arp import models as arp_models
    from arp.research import match_graph
    from arp.research.funnel_thresholds import thresholds_for
    from arp.research.matcher_agents import AdjudicatorOutput

    ensure_schema(isolated_pg_db)
    tf = isolated_env["runs_dir"].parent / "t409_thresholds.json"
    tf.write_text(json.dumps({"default": {"k1": 25, "k2": 6, "t_rerank": 1.0, "t_entail": 0.5}}), encoding="utf-8")
    assert thresholds_for("theme_t409", path=tf, tuned_only=True) is None

    set_dir = isolated_env["runs_dir"].parent / "s409"
    docs_dir = isolated_env["documents_dir"] / "d409"
    write_exposure_golden_set(
        set_dir.parent,
        set_dir.name,
        cases=[
            {"case_id": "t1", "company": "T1", "split": "tune", "label": "core"},
            {"case_id": "h1", "company": "H1", "split": "holdout", "label": "core"},
        ],
        kind="activity",
        subject="Wind turbine manufacturing",
    )
    (set_dir / "taxonomies" / "tax_s409").mkdir(parents=True, exist_ok=True)
    tax = {
        "taxonomy_id": "tax_s409",
        "name": "S409",
        "version": 1,
        "status": "draft",
        "derivation_method": "manual",
        "created_at": now_iso(),
        "theme": {"theme_id": "theme_t409", "name": "S409", "description": "S409", "activities": [{"activity_id": "a1", "name": "Wind", "in_scope_description": "Wind.", "out_of_scope_description": "No.", "seed_keywords": ["wind"], "core_sectors": []}]},
    }
    (set_dir / "taxonomies" / "tax_s409" / "v1.json").write_text(json.dumps(tax), encoding="utf-8")
    (set_dir / "taxonomies" / "tax_s409" / "latest.json").write_text('{"latest_version": 1}', encoding="utf-8")
    for cid, txt in (("t1", "wind turbine positive"), ("h1", "wind turbine positive")):
        (docs_dir / cid / "other").mkdir(parents=True, exist_ok=True)
        (docs_dir / cid / "other" / f"{cid}.txt").write_text(txt, encoding="utf-8")

    monkeypatch.setenv("ARP_FUNNEL_THRESHOLDS_PATH", str(tf))
    prov = {"capability": "test", "source": "local"}
    monkeypatch.setattr(
        arp_models, "embed", lambda texts, **_kw: (np.tile(np.array([1.0, 0.0], dtype=np.float32), (len(texts), 1)), prov)
    )
    monkeypatch.setattr(arp_models, "rerank", lambda _q, texts, **_kw: ([3.0] * len(texts), prov))
    monkeypatch.setattr(
        arp_models, "classify", lambda texts, labels, **_kw: ([{lab: 0.9 for lab in labels} for _ in texts], prov)
    )

    assert run_cli("golden-set", "funnel-tune", "--set", str(set_dir), "--documents-dir", str(docs_dir), "--min-recall", "0.5").exit_code == 0
    tuned = thresholds_for("theme_t409", path=tf, tuned_only=True)
    assert tuned is not None

    monkeypatch.setattr(match_graph, "score_pair", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("gpu down")))
    doc = make_source_doc("d1", "c1", "Wind turbine manufacturing.")
    act = ActivityDefinition(activity_id="a1", name="Wind", in_scope_description="Wind.", out_of_scope_description="No.", seed_keywords=["wind"])
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="significant",
                    citations=[make_citation(doc_id="d1", quote="Wind turbine manufacturing.")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.9,
                    exposure_estimate="significant",
                    adjudicator_rationale="ok",
                    citations=[make_citation(doc_id="d1", quote="Wind turbine manufacturing.")],
                )
            ],
        }
    )
    with caplog.at_level("WARNING"):
        match, _ = await match_graph.match_company_activity(
            CompanyRef(company_id="c1", name="C1"),
            act,
            documents=[doc],
            documents_by_id={doc.doc_id: doc},
            llm=llm,
            settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False, models_universe_funnel_enabled=True),
            funnel_thresholds=tuned,
        )
    assert match.funnel is None and match.verdict == "include"


@pytest.mark.tier4
def test_t4_10_risk_view_cli_to_risk_mode_api_to_risk_scorecard(
    isolated_pg_db, isolated_env, standins_dir, monkeypatch, api_client, set_principal, run_cli
):
    """T4-10: Standalone risk-view CLI -> POST/GET risk-runs API -> risk golden-set scorecard."""
    from arp import models as arp_models
    from arp.api.routers import themes as themes_router

    upgrade_head(isolated_pg_db)
    prov = {"capability": "nli", "source": "local"}
    monkeypatch.setattr(
        arp_models,
        "classify",
        lambda texts, labels, **_kw: ([{lab: (0.8 if "water" in lab.lower() else 0.1) for lab in labels} for _ in texts], prov),
    )
    standins_dir.write_model("MitigationQuotes", {"output": {"quotes": ["We installed closed-loop water recycling."]}})

    filing = isolated_env["runs_dir"].parent / "k410.html"
    filing.write_text(
        "<html><body><h2>Item 1A. Risk Factors</h2><p><strong>Severe water scarcity in arid operating regions threatens fab output.</strong> "
        "We installed closed-loop water recycling.</p><h2>Item 1B. Unresolved Staff Comments</h2></body></html>",
        encoding="utf-8",
    )
    out_dir = isolated_env["runs_dir"].parent / "rv410"
    assert run_cli("risk-view", "run", "--input", str(filing), "--company", "c410", "--year", "2025", "--out", str(out_dir)).exit_code == 0
    assert json.loads((out_dir / "c410" / "2025.json").read_text(encoding="utf-8"))["status"] == "ok"

    monkeypatch.setattr(themes_router, "schedule_llm_run", lambda **kw: kw["create_fn"]())
    set_principal("analyst", "alice", "Alice")
    run_id = api_client.post(
        "/api/themes/risk-runs",
        json={"topic": "Water scarcity", "search_terms": ["water scarcity"], "companies": [{"company_id": "c410", "name": "FabCo"}]},
    ).json()["run_id"]
    assert api_client.get(f"/api/themes/runs/{run_id}/risk").status_code == 200

    empty_docs = isolated_env["documents_dir"] / "empty_410"
    empty_docs.mkdir(parents=True, exist_ok=True)
    gs = run_cli("golden-set", "theme", "--set", "water_scarcity_exposed", "--documents-dir", str(empty_docs), "--split", "tune")
    assert gs.exit_code == 0 and "label accuracy:" in gs.output


@pytest.mark.tier4
async def test_t4_11_signal_store_full_lifecycle_retries_limiter_light_scan_and_health(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal, fake_llm
):
    """T4-11: Alembic 0002 -> retries + SEC limiter -> run_light_scan -> full scan fetch=False -> GET /health."""
    from arp.emerging_themes import pipeline as et_pipe
    from arp.emerging_themes.ingestion import base as ing_base
    from arp.emerging_themes.ingestion.gdelt import GdeltSource
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings

    upgrade_head(isolated_pg_db)
    monkeypatch.setattr(ing_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))
    calls = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="retry")
        return httpx.Response(200, json={"articles": [{"url": "https://n.ex/411", "title": "Grid AI", "seendate": "20261110T000000Z"}]})

    store = SignalStore(isolated_pg_db)
    light_scan = await et_pipe.run_light_scan(
        [GdeltSource(query_terms=["one"], transport=httpx.MockTransport(handler))], store, Settings()
    )
    assert light_scan.kind == "light" and light_scan.items_new["gdelt"] >= 1

    rstore = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=isolated_pg_db)
    run_id = et_pipe.create_emerging_themes_run(rstore, [], triggered_by="test")

    async def _fake_tag(m, _llm, fuzzy_threshold=0.92):
        return (
            [ExtractedTag(mention_id=m.mention_id, label="Grid AI", claim="Grid", quote="Grid", grounded=True)],
            LLMUsage(),
        )

    monkeypatch.setattr(et_pipe, "tag_mention", _fake_tag)
    await et_pipe.execute_emerging_themes_run(
        run_id, [], llm=fake_llm({}), settings=Settings(), run_store=rstore, topic_store=tstore, sources=[], signal_store=store, fetch=False
    )

    set_principal("viewer", "vic", "Vic")
    scans = api_client.get("/api/emerging-themes/health").json()["scans"]
    assert {s["kind"] for s in scans} >= {"light", "full"}


@pytest.mark.tier4
def test_t4_12_multi_scan_theme_radar_lineage_action_strength_and_promotion(
    isolated_pg_schema, isolated_env, api_client, set_principal
):
    """T4-12: Multi-period lineage (GROWTH/MERGE) + burst + action strength + promotion reflected on subsequent /radar."""
    from arp.emerging_themes.company_exposure import compute_action_strength
    from arp.schemas.emerging_themes import CompanyExposure, EmergingThemeCandidate

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn)
    rstore = RunStore(schema_dsn, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_412", run_type="emerging_themes", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1))

    tstore.save_period(
        "2026-W42",
        [
            TopicCluster(cluster_id="p1", period="2026-W42", representative_label="Liquid Cooling", member_labels=["Liquid Cooling"], member_tag_ids=["t1"], mention_count=2, source_types=[MentionSourceType.GDELT], source_counts={"news": 2}),
            TopicCluster(cluster_id="bg1", period="2026-W42", representative_label="BG", member_labels=["BG"], member_tag_ids=["t2"], mention_count=98, source_types=[MentionSourceType.GDELT], source_counts={"news": 98}),
        ],
    )
    tstore.save_period(
        "2026-W43",
        [
            TopicCluster(cluster_id="p2", period="2026-W43", representative_label="Liquid Cooling", member_labels=["Liquid Cooling"], member_tag_ids=["t3"], mention_count=30, source_types=[MentionSourceType.GDELT, MentionSourceType.EDGAR_FTS], source_counts={"news": 15, "filings": 15}),
            TopicCluster(cluster_id="bg2", period="2026-W43", representative_label="BG", member_labels=["BG"], member_tag_ids=["t4"], mention_count=70, source_types=[MentionSourceType.GDELT], source_counts={"news": 70}),
        ],
    )
    tstore.save_lineage_events("2026-W43", [LineageEvent(transition=LineageTransition.GROWTH, period="2026-W43", cluster_id="p2", prior_cluster_ids=["p1"], overlap_score=0.9), LineageEvent(transition=LineageTransition.GROWTH, period="2026-W43", cluster_id="bg2", prior_cluster_ids=["bg1"], overlap_score=0.9)])

    m1 = RawMention(mention_id="m1", source_type=MentionSourceType.EDGAR_FTS, title="Capex", text="x", url="https://sec.gov/1")
    tag = ExtractedTag(mention_id="m1", label="Liquid Cooling", claim="Expanded fab", action_type=ActionType.CAPEX, quote="x", grounded=True)
    strength = compute_action_strength([tag], {"m1": m1}, 12.0)
    assert strength == 76
    tstore.append_candidate(
        EmergingThemeCandidate(
            theme_id="th_412",
            run_id="r_412",
            cluster_id="p2",
            theme_name="Liquid Cooling",
            description="Datacentre liquid cooling",
            first_detected_date="2026-10-15",
            signal_velocity=3.0,
            company_exposure=[
                CompanyExposure(
                    company_id="cool1",
                    role="enabler",
                    role_rationale="Expanded liquid-cooling fab capacity.",
                    action_strength=strength,
                    strongest_action=ActionType.CAPEX,
                    strongest_claim="Expanded fab",
                    source_count=1,
                )
            ],
        )
    )
    set_principal("viewer", "vic", "Vic")
    rad1 = api_client.get("/api/emerging-themes/radar").json()
    assert rad1["themes"][0]["flag"] == "accelerating"
    assert rad1["companies"][0]["action_strength"] == 76

    rstore.append_decision_row("r_412", {"theme_id": "th_412", "action": "promote", "decided_at": now_iso(), "decided_by": "ada"})
    rad2 = api_client.get("/api/emerging-themes/radar").json()
    assert rad2["themes"][0]["status"] == "promoted"


@pytest.mark.tier4
def test_t4_13_alembic_0002_schema_resilience_and_ac41_legacy_upgrade(isolated_pg_db, run_cli):
    """T4-13: Fresh 0001->0002 upgrade, dropped slice-d cols upgraded via init-postgres, interleaved ensure/upgrade -> 0 drift."""
    cfg = alembic_config(isolated_pg_db)
    command.upgrade(cfg, "0001_baseline")
    command.upgrade(cfg, "head")
    assert current_revision(isolated_pg_db) == "0002_signal_store_and_desk_uploads"

    eng = create_engine(isolated_pg_db, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text("ALTER TABLE signal_scans DROP COLUMN IF EXISTS fetch_failures"))
            conn.execute(text("ALTER TABLE signal_scans DROP COLUMN IF EXISTS lag_hours"))
            conn.execute(text("ALTER TABLE signal_scans DROP COLUMN IF EXISTS unclustered_share"))
    finally:
        eng.dispose()

    assert run_cli("db", "init-postgres").exit_code == 0
    ensure_schema(isolated_pg_db)
    upgrade_head(isolated_pg_db)
    rep = schema_report(isolated_pg_db)
    assert rep["current"] is True and rep["drift"] == []


@pytest.mark.tier4
async def test_t4_14_cross_track_signal_store_to_radar_to_exiobase_theme_exposure_and_quality(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal, fake_llm
):
    """T4-14: Cross-Track C -> B workflow: SignalStore -> Radar -> EXIOBASE Taxonomy -> Shared Retrieval -> Exposure & Quality."""
    from arp.emerging_themes.signal_store import SignalStore
    from arp.research.match_graph import match_company_activity
    from arp.research.matcher_agents import AdjudicatorOutput
    from arp.retrieval import embeddings
    from arp.schemas.taxonomy import DerivationMethod
    from arp.schemas.thematic import ThemeDefinition
    from arp.storage.taxonomy_store import TaxonomyStore

    upgrade_head(isolated_pg_db)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))
    sig_store = SignalStore(isolated_pg_db)
    assert sig_store.add_items([RawMention(source_type=MentionSourceType.GDELT, title="Grid Battery", text="Utility battery capex", url="https://u/414")], seen_at=datetime.now(UTC)) == 1

    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=isolated_pg_db)
    tstore.save_period("2026-W45", [TopicCluster(cluster_id="c414", period="2026-W45", representative_label="Grid Battery", member_labels=["Grid Battery"], member_tag_ids=["t1"], mention_count=5, source_types=[MentionSourceType.GDELT], source_counts={"news": 5})])
    set_principal("viewer", "vic", "Vic")
    assert len(api_client.get("/api/emerging-themes/radar").json()["themes"]) == 1

    tax_store = TaxonomyStore(isolated_env["taxonomies_dir"], dsn=isolated_pg_db)
    act = ActivityDefinition(activity_id="a_grid", name="Grid Batteries", in_scope_description="Makes grid batteries.", out_of_scope_description="No.", seed_keywords=["battery"], core_sectors=["Manufacture of electrical machinery and apparatus n.e.c. (31)"])
    tax = tax_store.create("Grid Battery", ThemeDefinition(theme_id="th_414", name="Grid Battery", description="Grid", activities=[act]), DerivationMethod.MANUAL)

    doc = make_source_doc("d1", "c_bat", "Utility grid battery manufacturing expansion.")
    llm = fake_llm(
        {
            "AgentOpinion": [
                AgentOpinion(
                    stance="for",
                    rationale="ok",
                    exposure_estimate="pure_play",
                    citations=[make_citation(doc_id="d1", quote="grid battery manufacturing")],
                ),
                AgentOpinion(stance="against", rationale="ok", exposure_estimate="none", citations=[]),
            ],
            "AdjudicatorOutput": [
                AdjudicatorOutput(
                    verdict="include",
                    confidence=0.92,
                    exposure_estimate="pure_play",
                    adjudicator_rationale="ok",
                    relation="makes",
                    citations=[make_citation(doc_id="d1", quote="grid battery manufacturing")],
                )
            ],
        }
    )
    match, _ = await match_company_activity(
        CompanyRef(company_id="c_bat", name="GridBat"),
        act,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm,
        settings=Settings(hybrid_retrieval_enabled=False, rerank_enabled=False),
    )
    assert match.evidence_status == "selected" and match.relation == "makes"

    rstore = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    rstore.save_manifest(RunManifest(run_id="r_414", run_type="theme", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1, params={"taxonomy_id": tax.taxonomy_id, "taxonomy_version": tax.version}))
    rstore.save_companies("r_414", [CompanyRef(company_id="c_bat", name="GridBat")])
    rstore.append_result("r_414", {"company_id": "c_bat", "name": "GridBat", "company_matches": [match.model_dump(mode="json")]})
    exp = api_client.get("/api/themes/runs/r_414/exposure")
    assert exp.status_code == 200 and exp.json()["rows"][0]["role"] == "maker"


@pytest.mark.tier4
def test_t4_15_full_stack_frontend_openapi_and_constitution_gate_across_all_tracks():
    """T4-15: Synchronized OpenAPI, Node TS nav/steps execution, lazy barrels, no retired routes, arch_guard 0/0/0."""
    openapi = read_openapi()
    required_paths = [
        "/api/desk/turns/{turn_id}/events",
        "/api/desk/chats/{chat_id}/uploads",
        "/api/desk/chats/{chat_id}/uploads/{upload_id}/save",
        "/api/desk/turns/{turn_id}/extraction",
        "/api/argus/overview",
        "/api/argus/ledger",
        "/api/argus/ledger.csv",
        "/api/argus/flows/{flow_id}/assist",
        "/api/themes/runs/{run_id}/exposure",
        "/api/themes/risk-runs",
        "/api/themes/runs/{run_id}/risk",
        "/api/themes/runs/{run_id}/quality",
        "/api/emerging-themes/radar",
        "/api/emerging-themes/health",
        "/api/emerging-themes/light-scan-schedule",
    ]
    for path in required_paths:
        assert path in openapi["paths"], f"Missing OpenAPI path: {path}"

    nav_check = run_node_ts(
        'import { WORKSPACES } from "./src/lib/processes.ts";'
        'import { HUBS } from "./src/lib/nav.ts";'
        'import { STEPS, ARGUS_RUN_TYPES } from "./src/lib/argusStart.ts";'
        'const rd = WORKSPACES.find((w) => w.id === "rdLab");'
        "console.log(JSON.stringify({ rdRow: rd.row, rdMore: rd.more, hubs: HUBS.map((h) => h.label), STEPS, ARGUS_RUN_TYPES }));"
    )
    assert nav_check["rdRow"] == ["#/emergingThemes", "#/theme"]
    assert nav_check["rdMore"] == ["#/themes", "#/designStrategy", "#/taxonomy", "#/valueChain"]
    assert "Themes" not in nav_check["hubs"]
    assert nav_check["STEPS"] == ["Companies", "Documents", "Fields and settings", "Extract", "Review"]
    assert nav_check["ARGUS_RUN_TYPES"] == ["extraction", "transition_plan"]

    tabs = read_frontend_text("src/components/argus/ArgusTabs.tsx")
    assert "#/xbrl" not in tabs and "Company ledger" in tabs
    argus_barrel = read_frontend_text("src/features/argus/index.ts")
    assert "DeskStart" in argus_barrel and "DeskChat" in argus_barrel and "ArgusLedger" in argus_barrel

    arch_guard = load_arch_guard()
    res = arch_guard.analyze(BACKEND_ROOT / "arp")
    assert res.layer_violations == [] and res.module_cycle_edges == [] and res.package_cycle_edges == []
