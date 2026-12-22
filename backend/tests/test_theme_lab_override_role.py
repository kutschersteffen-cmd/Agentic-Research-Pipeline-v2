"""POST /api/rd-lab/workspaces/{id}/override needs the analyst role (spec theme-lab-real-data, AC-20)."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_taxonomy_store
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.workspace_store import ThemeWorkspaceStore, ThemeWorkspaceUpdate
from tests.test_theme_lab_slice5 import _MemoryRepo

BODY = {"expected_version": 0, "company_id": "c1", "activity_id": "a1", "old_tier": "Medium", "new_tier": "High", "rationale": "Verified."}


def _client(role: str, latest_version: int | None = None) -> tuple[TestClient, ThemeWorkspaceStore]:
    store = ThemeWorkspaceStore(_MemoryRepo())
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store
    theme = SimpleNamespace(version=latest_version) if latest_version else None
    app.dependency_overrides[get_taxonomy_store] = lambda: SimpleNamespace(get=lambda *_: theme)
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


def test_a_draft_save_cannot_set_the_lifecycle_state_or_version():
    client, store = _client("analyst")
    res = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": 0, "lifecycle_state": "ratified", "taxonomy_version": 7})
    assert res.status_code == 200
    saved = store.get("tax_h2")
    assert (saved.lifecycle_state, saved.taxonomy_version, saved.ratified_by) == ("draft", 1, None)


def test_a_ratified_workspace_refuses_a_draft_save_until_it_is_forked():
    client, store = _client("analyst")
    stored = store.get("tax_h2")
    store.save(
        "tax_h2",
        ThemeWorkspaceUpdate(expected_version=stored.version, lifecycle_state="ratified", taxonomy_version=2, thesis_text="frozen"),
    )
    version = store.get("tax_h2").version
    res = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": version, "thesis_text": "changed"})
    assert res.status_code == 409 and "fork" in res.json()["detail"]
    assert store.get("tax_h2").thesis_text == "frozen"
    forked = client.post("/api/rd-lab/workspaces/tax_h2/fork", json={"expected_version": version})
    assert forked.status_code == 200
    saved = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": forked.json()["version"], "thesis_text": "v3 draft"})
    assert saved.status_code == 200 and saved.json()["taxonomy_version"] == 3


def test_a_new_workspace_takes_the_version_of_its_theme_from_the_server():
    client, store = _client("analyst", latest_version=3)
    res = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": 0, "taxonomy_version": 1})
    assert res.status_code == 200
    assert store.get("tax_h2").taxonomy_version == 3  # the body's 1 is ignored


def test_a_change_to_a_submitted_workspace_sends_it_back_to_draft():
    client, store = _client("analyst")
    stored = store.get("tax_h2")
    store.save("tax_h2", ThemeWorkspaceUpdate(expected_version=stored.version, lifecycle_state="in_review", submitted_by="analyst1", thesis_text="submitted"))
    saved = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": store.get("tax_h2").version, "thesis_text": "edited"})
    assert saved.status_code == 200
    assert (saved.json()["lifecycle_state"], saved.json()["submitted_by"], saved.json()["thesis_text"]) == ("draft", None, "edited")

    client.post("/api/rd-lab/workspaces/tax_h2/submit", json={"expected_version": saved.json()["version"], "company_count": 2})
    assert store.get("tax_h2").lifecycle_state == "in_review"
    overridden = client.post("/api/rd-lab/workspaces/tax_h2/override", json={**BODY, "expected_version": store.get("tax_h2").version})
    assert overridden.status_code == 200
    assert (overridden.json()["lifecycle_state"], overridden.json()["submitted_by"]) == ("draft", None)
