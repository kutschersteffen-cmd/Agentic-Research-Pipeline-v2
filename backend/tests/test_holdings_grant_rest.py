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

RULE = {"name": "r", "comparator": "gt", "threshold_value": 0}
ROUTES = [
    ("GET", "/api/stewardship/worklist", None),
    ("GET", "/api/portfolio/monitor", None),
    ("POST", "/api/portfolio/ask", {"question": "exposure by sector"}),
    ("GET", "/api/holdings/holders", None),
    ("GET", "/api/stewardship/mandates", None),
    ("GET", "/api/stewardship/mandates/house/overlay", None),
    ("GET", "/api/value-chain/portfolio/p1", None),
    ("GET", "/api/stewardship/lifecycle/candidates", None),
    ("GET", "/api/stewardship/lifecycle/00000000-0000-0000-0000-000000000000/dossier", None),
    ("POST", "/api/portfolio/monitoring/rules", {**RULE, "rule_type": "concentration_threshold"}),
    ("POST", "/api/portfolio/monitoring/rules", {**RULE, "rule_type": "portfolio_aggregate_threshold", "field_id": "climate_carbon_intensity"}),
]
OPEN_TO_VIEWERS = ["/api/stewardship/mandates/clients", "/api/portfolio/portfolios", "/api/stewardship/worklist/scopes", "/api/stewardship/programmes"]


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


@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=[f"{r[0]} {r[1]} {(r[2] or {}).get('rule_type', '')}".strip() for r in ROUTES])
def test_user_without_the_grant_gets_403(client, method, path, body):
    r = call(client, method, path, body, "tv" * 12)
    assert (r.status_code, r.json()) == (403, {"detail": "Requires role 'holdings_reader'"})


@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=[f"{r[0]} {r[1]} {(r[2] or {}).get('rule_type', '')}".strip() for r in ROUTES])
def test_user_with_the_grant_gets_past_the_guard(client, method, path, body):
    assert call(client, method, path, body, "th" * 12).status_code != 403


@pytest.mark.parametrize("path", OPEN_TO_VIEWERS)
def test_routes_without_weights_stay_open_without_the_grant(client, path):
    assert call(client, "GET", path, None, "tv" * 12).status_code == 200


def test_a_rule_without_weights_can_be_saved_without_the_grant(client):
    body = {**RULE, "rule_type": "field_threshold", "field_id": "climate_carbon_intensity"}
    assert call(client, "POST", "/api/portfolio/monitoring/rules", body, "tv" * 12).status_code == 200


def test_company_holders_need_the_grant(client, pg):
    from arp.db import models as m
    from arp.db.companies import resolve
    from arp.db.session import transaction

    with transaction(pg) as s:
        cid = resolve(s, [(m.IdScheme.UNIVERSE, "acme")], name="Acme AG", allow_create=True).company_id
    for path in (f"/api/companies/{cid}", f"/api/companies/{cid}/ledger?tab=holdings"):
        body = call(client, "GET", path, None, "tv" * 12).json()
        body = body.get("content", body)
        assert body["holders_available"] is False and body["holders"] == []
        body = call(client, "GET", path, None, "th" * 12).json()
        body = body.get("content", body)
        assert body["holders_available"] is True


def test_alerts_of_holdings_rules_lose_their_figures_without_the_grant():
    from types import SimpleNamespace

    from arp.api.auth import Principal
    from arp.api.routers.portfolio import _redacted
    from arp.schemas.portfolio_monitoring import Alert

    store = SimpleNamespace(list_rules=lambda: [SimpleNamespace(rule_id="r1", rule_type="concentration_threshold"),
                                                 SimpleNamespace(rule_id="r2", rule_type="field_threshold")])
    alerts = [Alert(rule_id=rid, category="threshold_breach", scope_id="c1", observed_value=7.5, data_point_values={"c1": 7.5}, rationale="x")
              for rid in ("r1", "r2")]
    user = Principal(user_id="u", name="U", role="analyst", roles=[])
    hidden, shown = _redacted(alerts, store, user)
    assert (hidden.observed_value, hidden.data_point_values) == (None, None)
    assert (shown.observed_value, shown.rationale) == (7.5, "x")
    orphan = alerts[0].model_copy(update={"rule_id": "deleted"})  # its rule was cleared and deleted
    assert _redacted([orphan], store, user)[0].observed_value is None
    assert _redacted(alerts, store, user.model_copy(update={"roles": ["holdings_reader"]})) == alerts


def test_a_user_without_the_grant_cannot_retype_a_holdings_rule_or_pick_a_rule_id(client):
    created = call(client, "POST", "/api/portfolio/monitoring/rules", {**RULE, "rule_type": "concentration_threshold"}, "th" * 12).json()
    retyped = {**RULE, "rule_id": created["rule_id"], "rule_type": "field_threshold", "field_id": "climate_carbon_intensity"}
    assert call(client, "POST", "/api/portfolio/monitoring/rules", retyped, "tv" * 12).status_code == 403
    assert call(client, "POST", "/api/portfolio/monitoring/rules", retyped, "th" * 12).status_code == 200  # the grant holder may
    picked = call(client, "POST", "/api/portfolio/monitoring/rules", {**retyped, "rule_id": "rule_chosen"}, "tv" * 12).json()
    assert picked["rule_id"] != "rule_chosen"
    stored = [r["rule_id"] for r in call(client, "GET", "/api/portfolio/monitoring/rules", None, "tv" * 12).json()]
    assert "rule_chosen" not in stored and picked["rule_id"] in stored


def test_clear_and_delete_of_a_holdings_rule_need_the_grant(client):
    rules = "/api/portfolio/monitoring/rules"
    weight = call(client, "POST", rules, {**RULE, "rule_type": "concentration_threshold"}, "th" * 12).json()["rule_id"]
    field = call(client, "POST", rules, {**RULE, "rule_type": "field_threshold", "field_id": "climate_carbon_intensity"}, "tv" * 12).json()["rule_id"]
    for method, path, body in (("POST", f"{rules}/{weight}/clear-alerts", {"status": "resolved"}), ("DELETE", f"{rules}/{weight}", None)):
        assert call(client, method, path, body, "tv" * 12).status_code == 403
    assert call(client, "POST", f"{rules}/{field}/clear-alerts", {"status": "resolved"}, "tv" * 12).status_code == 200
    assert call(client, "DELETE", f"{rules}/{field}", None, "tv" * 12).status_code == 204
    assert call(client, "POST", f"{rules}/{weight}/clear-alerts", {"status": "resolved"}, "th" * 12).status_code == 200
    assert call(client, "DELETE", f"{rules}/{weight}", None, "th" * 12).status_code == 204
    assert call(client, "POST", f"{rules}/{weight}/clear-alerts", {"status": "resolved"}, "tv" * 12).status_code == 200  # gone: nothing to check
