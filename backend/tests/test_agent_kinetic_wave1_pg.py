"""Postgres acceptance tests for 1-click/2-click Kinetic Actions, Wave-1 reads, Skills v2 & MCP v2."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.agent.skills import Skill
from arp.api.main import app
from arp.config import get_settings
from arp.runtime.container import wire


@pytest.fixture
def client(monkeypatch, pg):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def test_one_click_low_risk_and_two_click_high_risk_actions(client):
    cat_resp = client.get("/api/semantic/actions/catalog")
    assert cat_resp.status_code == 200
    ids = {item["action_id"] for item in cat_resp.json()}
    assert {
        "theme_lab.create_research_folder",
        "argus.create_project",
        "rfp.create_draft_note",
        "reports.run_standard_report",
        "reports.create_presentation",
        "platform.enqueue_job",
    } <= ids

    low = client.post("/api/semantic/actions/execute", json={
        "action_id": "theme_lab.create_research_folder",
        "payload": {"name": "Grid Storage 2027", "question": "Which European utilities lead grid-scale BESS?"},
    })
    assert low.status_code == 200, low.text
    receipt = low.json()
    assert receipt["status"] == "EXECUTED"
    assert receipt["execution_result"]["created"] is True

    missing = client.post("/api/semantic/actions/execute", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
    })
    assert missing.status_code == 409

    prev = client.post("/api/semantic/actions/preview", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
    })
    assert prev.status_code == 200
    preview = prev.json()
    assert preview["risk_tier"] == "high"
    assert preview["approval_policy"] == "two_click_inspect"
    assert preview["preview_hash"]

    wrong = client.post("/api/semantic/actions/execute", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
        "preview_hash": "deadbeef0000",
    })
    assert wrong.status_code == 409


def test_wave1_discovery_workspace_reads_and_skills_v2(client):
    disc = client.post("/api/semantic/discover", json={"query": "theme lab research"})
    assert disc.status_code == 200
    ids = [i["id"] for i in disc.json()["items"]]
    assert "theme_lab.create_research_folder" in ids or "workspace:theme_lab" in ids

    for ws in ("theme_lab", "argus", "rfp", "reports"):
        resp = client.post("/api/semantic/workspace-read", json={"workspace": ws})
        assert resp.status_code == 200, f"{ws}: {resp.text}"
        assert resp.json()["workspace"] == ws

    jobs = client.get("/api/semantic/jobs/catalog")
    assert jobs.status_code == 200
    assert len(jobs.json()) >= 20

    sk = Skill("s", "d", ["read"], ["query_facts"], "body", min_trust_floor="published")
    assert sk.effective_trust_floor("accepted") == "published"
    sk_low = Skill("s2", "d", ["read"], ["query_facts"], "body", min_trust_floor="exploratory")
    assert sk_low.effective_trust_floor("accepted") == "accepted"


def test_mcp_v2_resources_and_prompts(client):
    r_res = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 1, "method": "resources/list", "params": {}})
    assert r_res.status_code == 200
    uris = {r["uri"] for r in r_res.json()["result"]["resources"]}
    assert {"arp://ontology", "arp://metrics", "arp://capabilities", "arp://actions"} <= uris

    r_read = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": "arp://actions"}})
    assert r_read.status_code == 200
    assert "theme_lab.create_research_folder" in r_read.json()["result"]["contents"][0]["text"]

    r_pr = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 3, "method": "prompts/list", "params": {}})
    assert r_pr.status_code == 200
    prompts = r_pr.json()["result"]["prompts"]
    assert len(prompts) >= 1

    r_get = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 4, "method": "prompts/get", "params": {"name": prompts[0]["name"]}})
    assert r_get.status_code == 200
    assert r_get.json()["result"]["messages"][0]["content"]["text"]
