"""Area 9 (Features 12 & 13 / PR F17): Ask ARP Assist, Desk Hand-Off, Review a Value & Inline PDF."""

from __future__ import annotations

import json
import re
import time

import pytest

from arp.argus.flows import ArgusFlow, FlowStore
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, now_iso
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from tests.e2e_roadmap.helpers import read_argus_page_text, read_frontend_text, read_openapi


def _create_flow(runs_dir, *, started_by: str = "alice", companies: list[CompanyRef] | None = None, run_id: str | None = None) -> ArgusFlow:
    store = FlowStore(runs_dir / "_flows")
    flow = store.create(Principal(user_id=started_by, name=started_by.title(), role="analyst"))
    flow.companies = companies or []
    flow.run_id = run_id
    if run_id:
        flow.step = 5
    return store.save(flow)


def _seed_review_flow(
    dsn: str,
    runs_dir,
    *,
    flow_owner: str = "alice",
    suggested: float | None = 1180.0,
    high_risk: bool = False,
) -> tuple[str, str, str]:
    run_id = "run_assist_s5"
    item_key = "kay:capex:2025-12-31"
    store = RunStore(dsn, runs_dir)
    store.save_manifest(
        RunManifest(run_id=run_id, run_type="extraction", status=JobStatus.COMPLETED, created_at=now_iso(), company_count=1)
    )
    store.save_companies(run_id, [CompanyRef(company_id="kay", name="Kay AG")])
    schema = DataPointSchema(
        schema_id="sch_assist",
        name="Assist Schema",
        fields=[
            FieldDefinition(
                field_id="capex",
                name="Capex",
                description="Capital expenditure.",
                data_type=FieldDataType.CURRENCY_AMOUNT,
                unit="EUR m",
                extraction_instructions="Extract total capex.",
                high_risk=high_risk,
            )
        ],
    )
    (store.run_dir(run_id) / "schema.json").write_text(schema.model_dump_json(indent=2), encoding="utf-8")
    alternatives = (
        [{"source": "verifier", "value": suggested, "raw_value_text": f"{suggested:,.0f}", "citations": []}]
        if suggested is not None
        else []
    )
    field_row = {
        "field_id": "capex",
        "field_name": "Capex",
        "value": 1200.0,
        "unit": "EUR m",
        "period_end": "2025-12-31",
        "route": "review",
        "confidence": 0.65,
        "citations": [{"doc_id": "d1", "quote": "Capex reached EUR 1,180 million.", "page": 4}],
        "alternatives": alternatives,
    }
    store.append_result(
        run_id,
        {
            "run_id": run_id,
            "schema_id": "sch_assist",
            "company_id": "kay",
            "name": "Kay AG",
            "fields": [field_row],
            "documents": [],
        },
    )
    payload = {
        "item_key": item_key,
        "company_id": "kay",
        "company_name": "Kay AG",
        "field_id": "capex",
        "field_name": "Capex",
        "period_end": "2025-12-31",
        "field": field_row,
    }
    store.append_review_item(run_id, payload)
    flow = _create_flow(runs_dir, started_by=flow_owner, companies=[CompanyRef(company_id="kay", name="Kay AG")], run_id=run_id)
    return flow.flow_id, run_id, item_key


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_assist_empty_message_steps_1_and_3_make_zero_llm_calls(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """Empty-message assist on Step 1 (empty & no-docs) and Step 3 returns deterministic replies with 0 LLM calls."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")

    f_empty = _create_flow(isolated_env["runs_dir"], started_by="alice", companies=[])
    r1 = api_client.post(f"/api/argus/flows/{f_empty.flow_id}/assist", json={"step": 1, "message": ""})
    assert r1.status_code == 200, r1.text
    assert r1.json() == {"say": "Add companies first.", "actions": []}

    f_nodocs = _create_flow(
        isolated_env["runs_dir"],
        started_by="alice",
        companies=[CompanyRef(company_id="nodocs_co", name="NoDocs Co")],
    )
    r2 = api_client.post(f"/api/argus/flows/{f_nodocs.flow_id}/assist", json={"step": 1, "message": "   "})
    assert r2.status_code == 200, r2.text
    assert r2.json()["say"] == "1 of 1 companies need a look."
    assert any(a["kind"] == "fetch_document" and a["id"] == "fetch:nodocs_co" for a in r2.json()["actions"])

    r3 = api_client.post(f"/api/argus/flows/{f_nodocs.flow_id}/assist", json={"step": 3, "message": ""})
    assert r3.status_code == 200, r3.text
    assert r3.json()["say"] == "Describe what you need and I'll draft fields."
    assert r3.json()["actions"][0]["id"] == "ask:0"
    assert r3.json()["actions"][0]["label"] == "Why Standard?"
    assert standins_dir.read_calls() == []


@pytest.mark.tier1
def test_t1_assist_non_empty_step_1_and_step_3_returns_actions_without_mutating_state(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """Non-empty Step 1 assist returns add_companies & ask actions while leaving flow JSON byte-identical."""
    ensure_schema(isolated_pg_db)
    flow = _create_flow(
        isolated_env["runs_dir"],
        started_by="alice",
        companies=[CompanyRef(company_id="acme", name="Acme")],
    )
    flow_path = isolated_env["runs_dir"] / "_flows" / f"{flow.flow_id}.json"
    before = flow_path.read_text(encoding="utf-8")

    standins_dir.write_model(
        "AssistReply",
        {
            "output": {
                "say": "I can add Siemens for you.",
                "action_ids": [],
                "add_companies": [{"name": "Siemens AG", "ticker": "SIE"}],
                "ask": ["Should I also check documents?"],
            }
        },
    )
    set_principal("analyst", "alice", "Alice")
    r = api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": "Add Siemens AG"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["say"] == "I can add Siemens for you."
    kinds = [a["kind"] for a in body["actions"]]
    assert "add_companies" in kinds and "ask" in kinds
    assert flow_path.read_text(encoding="utf-8") == before


@pytest.mark.tier1
def test_t1_desk_handoff_creates_argus_flow_with_step_3_draft_schema_and_desk_origin(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """POST /api/desk/turns/{id}/extraction returns 201 {flow_id} at step 3 with unreleased schema & desk_origin."""
    ensure_schema(isolated_pg_db)
    doc_dir = isolated_env["documents_dir"] / "acme" / "other"
    doc_dir.mkdir(parents=True, exist_ok=True)
    (doc_dir / "acme-2025.txt").write_text("Capex was EUR 900 million.", encoding="utf-8")
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Capex 900m.", "citations": []}]}})
    standins_dir.write_model(
        "_SchemaDraft",
        {
            "output": {
                "name": "Capex Draft",
                "description": "Drafted from Desk.",
                "fields": [
                    {
                        "field_id": "capex_total",
                        "name": "Total Capex",
                        "description": "Capital expenditure.",
                        "data_type": "currency_amount",
                        "unit": "EUR m",
                        "extraction_instructions": "Extract total group capex.",
                        "seed_keywords": ["capex"],
                    }
                ],
            }
        },
    )

    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "What was total capex?"}).json()["turn_id"]
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if live_api_client.get(f"/api/desk/turns/{tid}").json()["status"] != "running":
            break
        time.sleep(0.05)

    ho = live_api_client.post(f"/api/desk/turns/{tid}/extraction")
    assert ho.status_code == 201, ho.text
    flow_id = ho.json()["flow_id"]
    flow = live_api_client.get(f"/api/argus/flows/{flow_id}").json()
    assert flow["step"] == 3
    assert flow["source"] == "upload"
    assert flow["desk_origin"] == {"chat_id": cid, "turn_id": tid, "question": "What was total capex?"}
    assert flow["schema_choice"]["kind"] == "schema"
    assert flow["schema_choice"]["schema_id"] is not None

    ho2 = live_api_client.post(f"/api/desk/turns/{tid}/extraction")
    assert ho2.status_code == 201 and ho2.json()["flow_id"] != flow_id


@pytest.mark.tier1
def test_t1_assist_step_5_allowed_for_non_starter_analyst_and_suggests_verifier_edit(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """Step 5 assist allows any analyst/approver (not just starter) and suggests verifier correction with 0 LLM calls."""
    ensure_schema(isolated_pg_db)
    flow_id, _run_id, item_key = _seed_review_flow(isolated_pg_db, isolated_env["runs_dir"], flow_owner="alice", suggested=1180.0)

    set_principal("analyst", "bob", "Bob")
    r = api_client.post(f"/api/argus/flows/{flow_id}/assist", json={"step": 5, "message": "", "item_key": item_key})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "1180" in body["say"] or "1,180" in body["say"]
    assert body["actions"] and body["actions"][0]["kind"] == "propose_edit"
    assert body["actions"][0]["id"] == "edit:0"
    assert standins_dir.read_calls() == []


@pytest.mark.tier1
def test_t1_assist_and_handoff_registered_in_openapi_and_frontend_review_components():
    """OpenAPI exposes assist & extraction hand-off; frontend has ArgusReviewValue & PdfPageView contracts."""
    openapi = read_openapi()
    assert "/api/argus/flows/{flow_id}/assist" in openapi["paths"]
    assert "/api/desk/turns/{turn_id}/extraction" in openapi["paths"]

    review_tsx = read_argus_page_text("ArgusReviewValue.tsx")
    pdf_tsx = read_frontend_text("src/components/argus/PdfPageView.tsx")
    assert "Review a value" in review_tsx
    assert re.search(r"""aria-label\s*=\s*["']Queue["']""", review_tsx)
    assert "Open the page in the PDF" in review_tsx
    assert "Close the PDF" in pdf_tsx
    assert "Zoom in" in pdf_tsx and "Zoom out" in pdf_tsx


@pytest.mark.tier1
def test_t1_review_value_frontend_scopes_keyboard_nav_and_omits_escalate():
    """ArgusReviewValue scopes J/K/A/E/R inside Queue (never global window listener) and omits Escalate."""
    review_tsx = read_argus_page_text("ArgusReviewValue.tsx")
    assert not re.search(r"""window\.addEventListener\(\s*["']keydown["']""", review_tsx)
    assert not re.search(r"""document\.addEventListener\(\s*["']keydown["']""", review_tsx)
    assert "Approve" in review_tsx and "Edit value" in review_tsx and "Reject" in review_tsx
    assert "Escalate" not in review_tsx
    citation_panel = read_frontend_text("src/components/argus/CitationPanel.tsx")
    assert "Open page in PDF" in citation_panel


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_assist_enforces_403_422_and_owner_only_404_for_steps_1_and_3(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Viewer -> 403; invalid step or >2000 chars -> 422; non-owner on step 1/3 -> 404 'Extraction not found'."""
    ensure_schema(isolated_pg_db)
    flow = _create_flow(isolated_env["runs_dir"], started_by="alice")

    set_principal("viewer", "vic", "Vic")
    r_vic = api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": ""})
    assert r_vic.status_code == 403

    set_principal("analyst", "alice", "Alice")
    assert api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 2, "message": ""}).status_code == 422
    assert api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": "x" * 2001}).status_code == 422

    set_principal("analyst", "bob", "Bob")
    r_bob1 = api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": ""})
    assert r_bob1.status_code == 404 and r_bob1.json()["detail"] == "Extraction not found"
    r_bob3 = api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 3, "message": ""})
    assert r_bob3.status_code == 404 and r_bob3.json()["detail"] == "Extraction not found"


@pytest.mark.tier2
def test_t2_assist_step_5_missing_item_key_400_unfinished_409_and_unknown_item_404(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Step 5 assist returns 400 without item_key, 409 when run_id is None, and 404 on unknown item_key."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    f_unfin = _create_flow(isolated_env["runs_dir"], started_by="alice", run_id=None)

    r_400 = api_client.post(f"/api/argus/flows/{f_unfin.flow_id}/assist", json={"step": 5, "message": ""})
    assert r_400.status_code == 400 and r_400.json()["detail"] == "Pick a value first."

    r_409 = api_client.post(f"/api/argus/flows/{f_unfin.flow_id}/assist", json={"step": 5, "message": "", "item_key": "k1"})
    assert r_409.status_code == 409 and r_409.json()["detail"] == "This extraction has not finished."

    f_id, _, _ = _seed_review_flow(isolated_pg_db, isolated_env["runs_dir"], flow_owner="alice")
    r_404 = api_client.post(f"/api/argus/flows/{f_id}/assist", json={"step": 5, "message": "", "item_key": "no_such_item"})
    assert r_404.status_code == 404 and r_404.json()["detail"] == "Review item not found"


@pytest.mark.tier2
def test_t2_assist_model_failure_returns_502_exact_message(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """Model error during non-empty assist returns HTTP 502 with exact detail string."""
    ensure_schema(isolated_pg_db)
    flow = _create_flow(isolated_env["runs_dir"], started_by="alice")
    standins_dir.write_model("AssistReply", {"error": "upstream 500"})
    set_principal("analyst", "alice", "Alice")

    r = api_client.post(f"/api/argus/flows/{flow.flow_id}/assist", json={"step": 1, "message": "Help"})
    assert r.status_code == 502
    assert r.json()["detail"] == "The assistant could not answer. Try again."


@pytest.mark.tier2
def test_t2_desk_handoff_negative_statuses_403_404_409_400_and_502_write_nothing(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """Hand-off returns exact 403/404/409/400/502 errors and creates zero flows on failure."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid = api_client.post("/api/desk/chats", json={}).json()["id"]

    with transaction(isolated_pg_db) as s:
        t_run = m.DeskTurn(chat_id=cid, user_id="alice", question="q1", mode="quick", status="running", stages=[])
        t_fail = m.DeskTurn(chat_id=cid, user_id="alice", question="q2", mode="quick", status="failed", stages=[])
        t_done = m.DeskTurn(chat_id=cid, user_id="alice", question="q3", mode="quick", status="done", stages=[])
        s.add_all([t_run, t_fail, t_done])
        s.flush()
        id_run, id_fail, id_done = t_run.id, t_fail.id, t_done.id

    r_run = api_client.post(f"/api/desk/turns/{id_run}/extraction")
    assert r_run.status_code == 409 and r_run.json()["detail"] == "Wait for the answer to finish."

    r_fail = api_client.post(f"/api/desk/turns/{id_fail}/extraction")
    assert r_fail.status_code == 409 and r_fail.json()["detail"] == "This answer failed. Ask again first."

    r_empty = api_client.post(f"/api/desk/turns/{id_done}/extraction")
    assert r_empty.status_code == 400 and r_empty.json()["detail"] == "Add a company to the chat first."

    set_principal("analyst", "bob", "Bob")
    r_bob = api_client.post(f"/api/desk/turns/{id_done}/extraction")
    assert r_bob.status_code == 404 and r_bob.json()["detail"] == "Turn not found"

    set_principal("viewer", "vic", "Vic")
    r_vic = api_client.post(f"/api/desk/turns/{id_done}/extraction")
    assert r_vic.status_code == 403

    # Also test 502 on _SchemaDraft failure with valid company scope
    set_principal("analyst", "alice", "Alice")
    doc_dir = isolated_env["documents_dir"] / "acme" / "other"
    doc_dir.mkdir(parents=True, exist_ok=True)
    (doc_dir / "a.txt").write_text("Capex.", encoding="utf-8")
    api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    standins_dir.write_model("_SchemaDraft", {"error": "draft error"})
    r_502 = api_client.post(f"/api/desk/turns/{id_done}/extraction")
    assert r_502.status_code == 502 and r_502.json()["detail"] == "Could not draft the fields. Try again."
    flows_dir = isolated_env["runs_dir"] / "_flows"
    assert not list(flows_dir.glob("*.json")) if flows_dir.exists() else True


@pytest.mark.tier2
def test_t2_assist_step_5_empty_without_suggestion_returns_fallback_message(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Step 5 empty assist with suggested_correction=None returns 'Ask me about this value.' and []."""
    ensure_schema(isolated_pg_db)
    flow_id, _, item_key = _seed_review_flow(isolated_pg_db, isolated_env["runs_dir"], suggested=None)
    set_principal("analyst", "alice", "Alice")
    r = api_client.post(f"/api/argus/flows/{flow_id}/assist", json={"step": 5, "message": "", "item_key": item_key})
    assert r.status_code == 200
    assert r.json() == {"say": "Ask me about this value.", "actions": []}


@pytest.mark.tier2
def test_t2_assist_step_5_blind_second_reviewer_prompt_never_leaks_first_decision(
    isolated_pg_db, isolated_env, standins_dir, api_client, set_principal
):
    """A blind second reviewer's Step 5 assist prompt must never include the first reviewer's decision."""
    ensure_schema(isolated_pg_db)
    flow_id, run_id, item_key = _seed_review_flow(
        isolated_pg_db, isolated_env["runs_dir"], flow_owner="alice", high_risk=True
    )
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.append_decision_row(
        run_id,
        {
            "item_key": item_key,
            "decision": "approve",
            "step": "first",
            "second_required": True,
            "comment": "SECRET_FIRST_REVIEWER_NOTE_XYZ",
            "reviewer": "Alice",
            "user_id": "alice",
            "role": "analyst",
            "decided_at": now_iso(),
        },
    )
    standins_dir.write_model("AssistReply", {"output": {"say": "Check page 4.", "action_ids": [], "edits": [], "ask": []}})

    set_principal("analyst", "bob", "Bob")
    r = api_client.post(
        f"/api/argus/flows/{flow_id}/assist",
        json={"step": 5, "message": "Does the quote support 1200?", "item_key": item_key},
    )
    assert r.status_code == 200, r.text
    calls = standins_dir.read_calls("AssistReply")
    assert len(calls) == 1
    assert "SECRET_FIRST_REVIEWER_NOTE_XYZ" not in json.dumps(calls[0])
