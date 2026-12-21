"""POST /api/rd-lab/workspaces/{id}/override needs the analyst role (spec theme-lab-real-data, AC-20)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.workspace_store import ThemeWorkspaceStore
from tests.test_theme_lab_slice5 import _MemoryRepo

BODY = {"expected_version": 0, "company_id": "c1", "activity_id": "a1", "old_tier": "Medium", "new_tier": "High", "rationale": "Verified."}


def _client(role: str) -> tuple[TestClient, ThemeWorkspaceStore]:
    store = ThemeWorkspaceStore(_MemoryRepo())
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id=f"{role}1", name=role, role=role)
    return TestClient(app), store


def test_a_viewer_is_refused_and_the_override_log_stays_empty():
    client, store = _client("viewer")
    res = client.post("/api/rd-lab/workspaces/tax_h2/override", json=BODY)
    assert res.status_code == 403
    assert res.json()["detail"] == "Requires role 'analyst' or higher"
    assert store.get("tax_h2").override_log == []


def test_an_analyst_records_the_override_under_their_own_id():
    client, _ = _client("analyst")
    res = client.post("/api/rd-lab/workspaces/tax_h2/override", json=BODY)
    assert res.status_code == 200
    assert res.json()["override_log"][0]["actor"] == "analyst1"


def test_a_draft_save_keeps_the_override_log_and_review_stamps():
    client, store = _client("analyst")
    client.post("/api/rd-lab/workspaces/tax_h2/override", json=BODY)
    stored = store.get("tax_h2")
    draft = {"expected_version": stored.version, "override_log": [], "mnpi_doc_ids": ["x"], "submitted_by": "nobody", "thesis_text": "new"}
    res = client.put("/api/rd-lab/workspaces/tax_h2", json=draft)
    assert res.status_code == 200
    saved = res.json()
    assert saved["thesis_text"] == "new"
    assert [e["actor"] for e in saved["override_log"]] == ["analyst1"]
    assert saved["mnpi_doc_ids"] == [] and saved["submitted_by"] is None
