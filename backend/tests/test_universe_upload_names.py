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


def _post(client, route: str, name: str) -> str:
    """Uploads a one-company file called holdings.csv; `/upload` wants a universe file, the others a holdings export."""
    body = f"company_id,name\n{name},{name}\n" if route == "upload" else f"ticker,name\n{name},{name}\n"
    r = client.post(f"/api/universe/{route}", files={"file": ("holdings.csv", body, "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()["path"]


@pytest.mark.parametrize("route", ["upload", "raw-upload", "from-holdings"])
def test_same_file_name_other_content_keeps_the_first_path(client, route):
    first, second = _post(client, route, "Apple"), _post(client, route, "Shell")
    assert first != second
    assert "Apple" in Path(first).read_text() and "Shell" in Path(second).read_text()


@pytest.mark.parametrize("route", ["upload", "raw-upload", "from-holdings"])
def test_same_file_twice_is_one_file(client, route):
    assert _post(client, route, "Apple") == _post(client, route, "Apple")
