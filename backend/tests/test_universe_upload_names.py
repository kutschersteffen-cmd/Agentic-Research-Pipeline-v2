"""S7-01: two uploads under one file name are two stored files; the first one keeps its path and its content."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.routers import universe as universe_router
from arp.config import Settings


@pytest.fixture
def client(tmp_path):
    settings = Settings(runs_dir=tmp_path / "runs")
    app = FastAPI()
    app.include_router(universe_router.router)
    app.dependency_overrides[deps.settings_dep] = lambda: settings
    return TestClient(app)


def _post(client, name: str) -> str:
    """Uploads a one-company universe file called holdings.csv."""
    r = client.post("/api/universe/upload", files={"file": ("holdings.csv", f"company_id,name\n{name},{name}\n", "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()["path"]


def test_same_file_name_other_content_keeps_the_first_path(client):
    first, second = _post(client, "Apple"), _post(client, "Shell")
    assert first != second
    assert "Apple" in Path(first).read_text() and "Shell" in Path(second).read_text()


def test_same_file_twice_is_one_file(client):
    assert _post(client, "Apple") == _post(client, "Apple")
