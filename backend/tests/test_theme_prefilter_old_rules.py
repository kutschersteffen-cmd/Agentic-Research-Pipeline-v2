"""A data rule stored in an older Theme Lab shape answers the pre-filter with 422 and a way out, not 500 (review finding S3-02)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.workspace_store import ThemeWorkspaceStore, ThemeWorkspaceUpdate
from tests.test_theme_lab_slice5 import _MemoryRepo


def test_a_stored_rule_in_the_old_shape_answers_422_not_500():
    store = ThemeWorkspaceStore(_MemoryRepo())
    old_rule = {"id": "r1", "op": ">=", "missingPolicy": "keep"}  # what an older Theme Lab wrote
    store.save("tax_h2", ThemeWorkspaceUpdate(expected_version=0, data_rules=[old_rule]))
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store
    res = TestClient(app).post("/api/rd-lab/workspaces/tax_h2/prefilter-cascade", json={"companies": [{"company_id": "c1", "name": "A"}]})
    assert res.status_code == 422
    assert "old shape" in res.json()["detail"]
