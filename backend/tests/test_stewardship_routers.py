"""Tests for Feature F16: 6-router stewardship decomposition, zero duplicate routes, and compatibility shim."""

from __future__ import annotations

from collections import Counter

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from arp.api.auth import authorize, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.api.routers import (
    stewardship,
    stewardship_cases,
    stewardship_lifecycle,
    stewardship_policies,
    stewardship_programmes,
    stewardship_reporting,
    stewardship_voice,
)
from arp.config import Settings

ORIGINAL_52_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/stewardship/streams"),
    ("POST", "/api/stewardship/streams"),
    ("GET", "/api/stewardship/streams/{stream_id}/flow"),
    ("POST", "/api/stewardship/streams/{stream_id}/decisions"),
    ("POST", "/api/stewardship/streams/{stream_id}/build"),
    ("POST", "/api/stewardship/tiers/confirm"),
    ("GET", "/api/stewardship/tiers"),
    ("POST", "/api/stewardship/tiers/bilateral"),
    ("POST", "/api/stewardship/tiers/bilateral/{issuer_id}/withdraw"),
    ("GET", "/api/stewardship/policies/{policy_id}"),
    ("GET", "/api/stewardship/policies/{policy_id}/versions/{version}"),
    ("POST", "/api/stewardship/policies/{policy_id}/versions"),
    ("POST", "/api/stewardship/policies/{policy_id}/activate"),
    ("GET", "/api/stewardship/catalogue"),
    ("GET", "/api/stewardship/universe"),
    ("PUT", "/api/stewardship/universe"),
    ("GET", "/api/stewardship/decision-inputs"),
    ("GET", "/api/stewardship/studio/coverage/inputs"),
    ("POST", "/api/stewardship/studio/coverage/preview"),
    ("POST", "/api/stewardship/studio/voting/preview"),
    ("GET", "/api/stewardship/studio/monitoring/triggers"),
    ("GET", "/api/stewardship/triggers"),
    ("POST", "/api/stewardship/triggers/{trigger_id}/transition"),
    ("POST", "/api/stewardship/studio/monitoring/preview"),
    ("POST", "/api/stewardship/monitoring/open-engagement"),
    ("GET", "/api/stewardship/studio/escalation/recommendations"),
    ("POST", "/api/stewardship/studio/escalation/preview"),
    ("GET", "/api/stewardship/studio/escalation/client-example"),
    ("POST", "/api/stewardship/streams/{stream_id}/studio/escalation/preview"),
    ("POST", "/api/stewardship/streams/{stream_id}/exceptions"),
    ("GET", "/api/stewardship/streams/{stream_id}/report"),
    ("GET", "/api/stewardship/streams/{stream_id}/report.pptx"),
    ("GET", "/api/stewardship/streams/{stream_id}/program"),
    ("POST", "/api/stewardship/streams/{stream_id}/program/simulate"),
    ("PUT", "/api/stewardship/streams/{stream_id}/program"),
    ("GET", "/api/stewardship/streams/{stream_id}/program/proposal.pptx"),
    ("POST", "/api/stewardship/streams/{stream_id}/program/approve"),
    ("GET", "/api/stewardship/streams/{stream_id}/program/monitor"),
    ("POST", "/api/stewardship/streams/{stream_id}/program/runs"),
    ("POST", "/api/stewardship/style/check"),
    ("GET", "/api/stewardship/drafts"),
    ("POST", "/api/stewardship/drafts"),
    ("PUT", "/api/stewardship/drafts/{draft_id}"),
    ("POST", "/api/stewardship/drafts/{draft_id}/approve"),
    ("POST", "/api/stewardship/drafts/{draft_id}/sent"),
    ("GET", "/api/stewardship/tracking"),
    ("POST", "/api/stewardship/tracking/commitments"),
    ("POST", "/api/stewardship/tracking/commitments/{commitment_id}"),
    ("POST", "/api/stewardship/tracking/close"),
    ("GET", "/api/stewardship/tracking/case-study/{company_id}/{issue_id}"),
    ("GET", "/api/stewardship/benchmarks"),
    ("POST", "/api/stewardship/benchmarks"),
}


def _iter_api_routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _iter_api_routes(route.original_router.routes)
        elif hasattr(route, "routes"):
            yield from _iter_api_routes(route.routes)


def test_all_52_original_routes_preserved_with_zero_duplicates():
    pairs = [
        (method, route.path)
        for route in _iter_api_routes(app.routes)
        for method in (route.methods or ())
        if method not in ("HEAD", "OPTIONS")
    ]
    counts = Counter(pairs)
    dupes = {k: v for k, v in counts.items() if v > 1}
    assert dupes == {}, f"Duplicate routes detected: {dupes}"
    missing = ORIGINAL_52_ROUTES - set(pairs)
    assert missing == set(), f"Missing original stewardship routes: {missing}"


def test_shim_reexports_preserve_symbol_identity():
    assert stewardship.monitoring_triggers is stewardship_cases.monitoring_triggers
    assert stewardship.create_stream is stewardship_programmes.create_stream
    assert stewardship.get_tiers is stewardship_lifecycle.get_tiers
    assert stewardship.escalation_recommendations is stewardship_voice.escalation_recommendations
    assert stewardship.activate_policy_version is stewardship_policies.activate_policy_version
    assert stewardship.get_client_report_pptx is stewardship_reporting.get_client_report_pptx


def test_unauthenticated_requests_rejected_401_across_all_six_routers(tmp_path):
    users = tmp_path / "users.json"
    users.write_text('{"users": []}', encoding="utf-8")
    saved_overrides = dict(app.dependency_overrides)
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides[settings_dep] = lambda: Settings(users_file=users, auth_mode="local")
    try:
        client = TestClient(app)
        for path in (
            "/api/stewardship/triggers",
            "/api/stewardship/streams",
            "/api/stewardship/tiers",
            "/api/stewardship/studio/escalation/client-example",
            "/api/stewardship/catalogue",
            "/api/stewardship/reporting/layer-a",
        ):
            assert client.get(path).status_code == 401, path
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved_overrides)
