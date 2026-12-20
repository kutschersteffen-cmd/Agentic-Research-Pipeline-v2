"""The `holdings_reader` grant on the REST routes that return holdings weights or amounts (audit 2026-12-20, B3-02).

Before this, only the semantic layer checked the grant, so a viewer without it read the same numbers through the
screens' own routes."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings

ROUTES = [
    ("GET", "/api/stewardship/worklist", None),
    ("GET", "/api/portfolio/monitor", None),
    ("POST", "/api/portfolio/ask", {"question": "exposure by sector"}),
    ("GET", "/api/holdings/holders", None),
    ("GET", "/api/stewardship/mandates", None),
    ("GET", "/api/stewardship/mandates/house/overlay", None),
    ("GET", "/api/value-chain/portfolio/p1", None),
]
OPEN_TO_VIEWERS = ["/api/portfolio/portfolios", "/api/stewardship/worklist/scopes", "/api/stewardship/programmes"]


@pytest.fixture
def client(pg, tmp_path):
    users = tmp_path / "users.json"
    rows = [
        {"token": "tv" * 12, "user_id": "u_v", "name": "V", "role": "analyst"},
        {"token": "th" * 12, "user_id": "u_h", "name": "H", "role": "analyst", "roles": ["holdings_reader"]},
    ]
    users.write_text(json.dumps({"users": rows}))
    app.dependency_overrides.clear()  # an autouse fixture signs everyone in
    app.dependency_overrides[settings_dep] = lambda: Settings(
        auth_mode="local", users_file=users, postgres_dsn=pg, sandbox_shared_secret="s", runs_dir=tmp_path / "runs",
        portfolios_dir=tmp_path / "pf")
    yield TestClient(app)
    app.dependency_overrides.clear()


def call(client, method, path, body, token):
    return client.request(method, path, json=body, headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=[r[1] for r in ROUTES])
def test_user_without_the_grant_gets_403(client, method, path, body):
    r = call(client, method, path, body, "tv" * 12)
    assert (r.status_code, r.json()) == (403, {"detail": "Requires role 'holdings_reader'"})


@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=[r[1] for r in ROUTES])
def test_user_with_the_grant_gets_past_the_guard(client, method, path, body):
    assert call(client, method, path, body, "th" * 12).status_code != 403


@pytest.mark.parametrize("path", OPEN_TO_VIEWERS)
def test_routes_without_weights_stay_open_without_the_grant(client, path):
    assert call(client, "GET", path, None, "tv" * 12).status_code == 200
