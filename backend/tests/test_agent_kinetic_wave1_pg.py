"""Postgres acceptance tests for 1-click/2-click Kinetic Actions (real domain stores), Wave-1 reads, Skills v2 & MCP v2."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.agent.skills import Skill, load_skills
from arp.api.auth import current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.domains.argus.projects import store as argus_projects
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.runtime.container import wire


@pytest.fixture
def client(monkeypatch, pg):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def test_one_click_and_two_click_kinetic_actions_real_stores(client, pg):
    cat_resp = client.get("/api/semantic/actions/catalog")
    assert cat_resp.status_code == 200
    by_id = {item["action_id"]: item for item in cat_resp.json()}
    assert {
        "theme_lab.create_research_folder",
        "argus.create_project",
        "rfp.create_draft_note",
        "reports.run_standard_report",
        "reports.create_presentation",
        "platform.enqueue_job",
    } <= set(by_id)
    assert by_id["theme_lab.create_research_folder"]["risk_tier"] == "low"
    assert by_id["argus.create_project"]["risk_tier"] == "medium"
    assert by_id["platform.enqueue_job"]["risk_tier"] == "high"
    assert by_id["platform.enqueue_job"]["required_role"] == "approver"

    # 1-click Theme Lab folder -> real ResearchFolderStore + idempotency key
    low = client.post("/api/semantic/actions/execute", json={
        "action_id": "theme_lab.create_research_folder",
        "payload": {"name": "Grid Storage 2027", "question": "Which European utilities lead grid-scale BESS?"},
        "idempotency_key": "idem-folder-1",
    })
    assert low.status_code == 200, low.text
    receipt = low.json()
    assert receipt["status"] == "EXECUTED"
    assert receipt["execution_result"]["created"] is True
    assert any(f.title == "Grid Storage 2027" for f in ResearchFolderStore(pg).all())

    # Clear in-memory cache to prove idempotency survives restart via ActionStore (Postgres)
    from arp.platform.semantic import action_registry as ar

    ar._IDEMPOTENCY_CACHE.clear()
    low_replay = client.post("/api/semantic/actions/execute", json={
        "action_id": "theme_lab.create_research_folder",
        "payload": {"name": "Grid Storage 2027"},
        "idempotency_key": "idem-folder-1",
    })
    assert low_replay.status_code == 200
    assert low_replay.json()["action_id"] == receipt["action_id"]

    # Four-eyes opt-in holds action in PENDING_APPROVAL instead of self-approving
    four_eyes = client.post("/api/semantic/actions/execute", json={
        "action_id": "theme_lab.create_research_folder",
        "payload": {"name": "Four Eyes Folder 2027"},
        "idempotency_key": "idem-4eyes-1",
        "four_eyes": True,
    })
    assert four_eyes.status_code == 200, four_eyes.text
    assert four_eyes.json()["status"] == "PENDING_APPROVAL"

    # 1-click RFP library entry -> real SQL rfp_library_entries
    rfp_exec = client.post("/api/semantic/actions/execute", json={
        "action_id": "rfp.create_draft_note",
        "payload": {
            "question": "How does ARP enforce MNPI walls?",
            "answer": "Fail-closed wall_id barrier plus restricted-issuer checks across all write-backs (2027).",
            "tags": ["compliance", "mnpi"],
        },
    })
    assert rfp_exec.status_code == 200, rfp_exec.text
    assert rfp_exec.json()["execution_result"]["created"] is True

    # 2-click medium-risk Argus project -> 409 without preview_hash, succeeds after preview into real SQL projects
    argus_no_hash = client.post("/api/semantic/actions/execute", json={
        "action_id": "argus.create_project",
        "payload": {"name": "EU Utilities 2027", "description": "Capex extraction"},
    })
    assert argus_no_hash.status_code == 409

    argus_prev = client.post("/api/semantic/actions/preview", json={
        "action_id": "argus.create_project",
        "payload": {"name": "EU Utilities 2027", "description": "Capex extraction"},
    })
    assert argus_prev.status_code == 200
    argus_hash = argus_prev.json()["preview_hash"]

    argus_exec = client.post("/api/semantic/actions/execute", json={
        "action_id": "argus.create_project",
        "payload": {"name": "EU Utilities 2027", "description": "Capex extraction"},
        "preview_hash": argus_hash,
    })
    assert argus_exec.status_code == 200, argus_exec.text
    assert any(p.name == "EU Utilities 2027" for p in argus_projects.list_projects())

    # 2-click medium-risk Reports actions
    for aid, payload in (
        ("reports.run_standard_report", {"report_type": "company_brief", "entity_id": "comp-1"}),
        ("reports.create_presentation", {"title": "Grid Storage Deck", "prompt": "Summarize EU grid storage leaders"}),
    ):
        pr = client.post("/api/semantic/actions/preview", json={"action_id": aid, "payload": payload})
        assert pr.status_code == 200, pr.text
        ex = client.post("/api/semantic/actions/execute", json={
            "action_id": aid, "payload": payload, "preview_hash": pr.json()["preview_hash"],
        })
        assert ex.status_code == 200, ex.text
        assert ex.json()["status"] == "EXECUTED"


def test_high_risk_enqueue_job_policy_and_allowlist(client):
    # Non-allowlisted job kind is blocked fail-closed (403) even for approver
    blocked = client.post("/api/semantic/actions/preview", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "arbitrary_dangerous_job", "params": {}},
    })
    assert blocked.status_code == 403

    # Missing preview_hash -> 409
    missing = client.post("/api/semantic/actions/execute", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
    })
    assert missing.status_code == 409

    # Valid preview -> wrong hash 409 -> right hash 200
    prev = client.post("/api/semantic/actions/preview", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
    })
    assert prev.status_code == 200
    preview = prev.json()
    assert preview["risk_tier"] == "high"
    assert preview["approval_policy"] == "two_click_inspect"

    wrong = client.post("/api/semantic/actions/execute", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
        "preview_hash": "deadbeef0000",
    })
    assert wrong.status_code == 409

    ok = client.post("/api/semantic/actions/execute", json={
        "action_id": "platform.enqueue_job",
        "payload": {"job_kind": "presentation", "params": {}},
        "preview_hash": preview["preview_hash"],
    })
    assert ok.status_code == 200, ok.text
    assert ok.json()["execution_result"]["status"] == "queued"

    # Analyst cannot execute high-risk approver action (403)
    prev_override = app.dependency_overrides.get(current_user)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a1", name="Analyst", role="analyst", auth_mode="oidc")
    try:
        analyst_blocked = client.post(
            "/api/semantic/actions/preview",
            json={"action_id": "platform.enqueue_job", "payload": {"job_kind": "presentation", "params": {}}},
        )
        assert analyst_blocked.status_code == 403
    finally:
        if prev_override is None:
            app.dependency_overrides.pop(current_user, None)
        else:
            app.dependency_overrides[current_user] = prev_override

    # Unknown action -> 404, invalid payload -> 422
    assert client.post("/api/semantic/actions/preview", json={"action_id": "no.such.action", "payload": {}}).status_code == 404
    assert client.post("/api/semantic/actions/preview", json={"action_id": "theme_lab.create_research_folder", "payload": {"name": "x"}}).status_code == 422


def test_wave1_discovery_workspace_reads_and_skills_v2(client, tmp_path):
    # Viewer+ can call query_router discover & workspace-read
    prev_override = app.dependency_overrides.get(current_user)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v1", name="Viewer", role="viewer", auth_mode="oidc")
    try:
        disc = client.post("/api/semantic/query/discover", json={"query": "theme lab"})
        assert disc.status_code == 200, disc.text
        ids = [i["id"] for i in disc.json()["items"]]
        assert "theme_lab.create_research_folder" in ids or "workspace:theme_lab" in ids

        for ws in ("theme_lab", "argus", "rfp", "reports"):
            resp = client.post("/api/semantic/query/workspace-read", json={"workspace": ws})
            assert resp.status_code == 200, f"{ws}: {resp.text}"
            assert resp.json()["workspace"] == ws
    finally:
        if prev_override is None:
            app.dependency_overrides.pop(current_user, None)
        else:
            app.dependency_overrides[current_user] = prev_override

    jobs_resp = client.get("/api/semantic/jobs/catalog")
    assert jobs_resp.status_code == 200
    assert len(jobs_resp.json()) >= 20
    filtered = client.get("/api/semantic/jobs/catalog", params={"domain": "reports"})
    assert filtered.status_code == 200
    assert all(j["domain"] == "reports" for j in filtered.json())

    # Skills v2 trust floor uses real _FLOOR_DEPTH (published=1 stricter than accepted=5)
    sk_pub = Skill("s", "d", ["read"], ["query_facts"], "body", min_trust_floor="published")
    assert sk_pub.effective_trust_floor("accepted") == "published"
    assert sk_pub.effective_trust_floor("include_proxies") == "published"
    sk_loose = Skill("s2", "d", ["read"], ["query_facts"], "body", min_trust_floor="include_proxies")
    assert sk_loose.effective_trust_floor("published") == "published"
    assert sk_loose.effective_trust_floor("accepted") == "accepted"

    # Skills v2 frontmatter loader parses new fields and rejects invalid trust floor
    sk_dir = tmp_path / "board-brief"
    sk_dir.mkdir()
    (sk_dir / "SKILL.md").write_text(
        "---\n"
        "name: board-brief\n"
        "description: Board brief skill\n"
        "routes: read\n"
        "capabilities: query_facts\n"
        "min_trust_floor: published\n"
        "required_metrics: revenue, ebitda\n"
        "target_agents: analyst, research\n"
        "output_contract: executive_summary_v1\n"
        "---\n"
        "Always cite published figures.\n",
        encoding="utf-8",
    )
    loaded = load_skills(tmp_path)
    assert len(loaded) == 1
    assert loaded[0].min_trust_floor == "published"
    assert loaded[0].required_metrics == ("revenue", "ebitda")
    assert loaded[0].target_agents == ("analyst", "research")
    assert loaded[0].output_contract == "executive_summary_v1"

    bad_dir = tmp_path / "bad-floor"
    bad_dir.mkdir()
    (bad_dir / "SKILL.md").write_text(
        "---\nname: bad-floor\ndescription: Bad\nroutes: read\ncapabilities: query_facts\nmin_trust_floor: made_up\n---\nBody.\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown min_trust_floor"):
        load_skills(tmp_path)


def test_mcp_v2_resources_and_prompts(client):
    r_res = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 1, "method": "resources/list", "params": {}})
    assert r_res.status_code == 200
    uris = {r["uri"] for r in r_res.json()["result"]["resources"]}
    assert {"arp://ontology", "arp://metrics", "arp://capabilities", "arp://actions"} <= uris

    for uri in ("arp://ontology", "arp://metrics", "arp://capabilities", "arp://actions"):
        r_read = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": uri}})
        assert r_read.status_code == 200, f"{uri}: {r_read.text}"
        assert r_read.json()["result"]["contents"][0]["text"]

    r_bad_uri = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "arp://unknown"}})
    assert r_bad_uri.json()["error"]["code"] == -32602

    r_pr = client.post("/api/mcp/v2", json={"jsonrpc": "2.0", "id": 4, "method": "prompts/list", "params": {}})
    assert r_pr.status_code == 200
    prompts = r_pr.json()["result"]["prompts"]
    assert len(prompts) >= 1

    r_get = client.post("/api/mcp/v2", json={
        "jsonrpc": "2.0", "id": 5, "method": "prompts/get",
        "params": {"name": prompts[0]["name"], "arguments": {"question": "Summarize holdings"}},
    })
    assert r_get.status_code == 200
    assert "Summarize holdings" in r_get.json()["result"]["messages"][0]["content"]["text"]

    # Non-dict arguments must return JSON-RPC INVALID_PARAMS (-32602), never 500
    r_bad_args = client.post("/api/mcp/v2", json={
        "jsonrpc": "2.0", "id": 6, "method": "prompts/get",
        "params": {"name": prompts[0]["name"], "arguments": "not-a-dict"},
    })
    assert r_bad_args.status_code == 200
    assert r_bad_args.json()["error"]["code"] == -32602
