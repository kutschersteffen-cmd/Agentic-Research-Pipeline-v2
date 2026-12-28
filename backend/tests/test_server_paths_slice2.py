"""server-paths-upload-limits slice 2: the revenue catalogue of a theme run is an uploaded file (unit side of AC-31, AC-72)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import current_user
from arp.api.main import app
from tests.conftest import PRINCIPAL

HOLDINGS = "ticker,name,weight\nAAA,Alpha,60\nBBB,Beta,40\n"
NOT_CATALOGUE = {"detail": "Catalogue file must be an uploaded file."}
NO_TAXONOMY = {"detail": "Taxonomy not found: none"}
COMPANIES = [{"company_id": "a", "name": "A"}]


@pytest.fixture
def env(pg, tmp_path, monkeypatch):
    for name, sub in [("RUNS_DIR", "runs"), ("TAXONOMIES_DIR", "tax")]:
        monkeypatch.setenv(f"ARP_{name}", str(tmp_path / sub))
    from arp.config import get_settings

    get_settings.cache_clear()
    app.dependency_overrides[current_user] = lambda: PRINCIPAL
    app.dependency_overrides[deps.get_registry] = lambda: None
    client = TestClient(app, raise_server_exceptions=False)
    outside = tmp_path / "outside.csv"
    outside.write_text(HOLDINGS)
    uploaded = tmp_path / "runs" / "_universes" / "h1.csv"
    uploaded.parent.mkdir(parents=True)
    uploaded.write_text(HOLDINGS)
    yield client, str(uploaded), str(outside)
    app.dependency_overrides.clear()


def test_theme_run_reads_an_uploaded_catalogue_only(env):
    client, c, outside = env
    body = {"taxonomy_id": "none", "companies": COMPANIES}
    r = client.post("/api/themes/runs", json={**body, "revenue_catalogue_path": outside})  # AC-31
    assert (r.status_code, r.json()) == (400, NOT_CATALOGUE)
    for path in ("", c):  # AC-72
        r = client.post("/api/themes/runs", json={**body, "revenue_catalogue_path": path})
        assert (r.status_code, r.json()) == (404, NO_TAXONOMY), path
