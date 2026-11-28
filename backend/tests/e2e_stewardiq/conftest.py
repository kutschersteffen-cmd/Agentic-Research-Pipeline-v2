"""Shared pytest harness for StewardIQ opaque-box E2E tests (Tiers 1-4).

Design guarantees:
- Registers `e2e`, `tier1`, `tier2`, `tier3`, `tier4` markers locally without touching
  `backend/pyproject.toml`.
- Automatically marks every test collected under `backend/tests/e2e_stewardiq/` with
  `pytest.mark.e2e` so baseline CI (`pytest -m "not e2e and not slow"`) remains isolated.
- Overrides parent `backend/tests/conftest.py`'s autouse `_signed_in_approver` fixture
  locally so every E2E API test exercises real `ARP_AUTH_MODE=local` bearer-token RBAC
  and Four-Eyes authorization checks.
- Avoids top-level imports of M1-M5 symbols so `pytest --collect-only` succeeds cleanly
  at all stages while genuine runtime assertions execute against the live application.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

E2E_USERS: tuple[dict[str, Any], ...] = (
    {
        "token": "tok_e2e_viewer_1",
        "user_id": "viewer_1",
        "name": "E2E Viewer One",
        "role": "viewer",
        "roles": ["snapshot_reader", "holdings_reader"],
    },
    {
        "token": "tok_e2e_analyst_1",
        "user_id": "analyst_1",
        "name": "E2E Analyst One",
        "role": "analyst",
        "roles": ["snapshot_reader", "holdings_reader"],
    },
    {
        "token": "tok_e2e_analyst_2",
        "user_id": "analyst_2",
        "name": "E2E Analyst Two",
        "role": "analyst",
        "roles": ["snapshot_reader", "holdings_reader"],
    },
    {
        "token": "tok_e2e_approver_1",
        "user_id": "approver_1",
        "name": "E2E Approver One",
        "role": "approver",
        "roles": ["snapshot_reader", "holdings_reader"],
    },
    {
        "token": "tok_e2e_approver_2",
        "user_id": "approver_2",
        "name": "E2E Approver Two",
        "role": "approver",
        "roles": ["snapshot_reader", "holdings_reader"],
    },
    {
        "token": "tok_e2e_mixed_approver",
        "user_id": "  Alice.Approver@Corp.COM  ",
        "name": "Alice Approver",
        "role": "approver",
        "roles": ["snapshot_reader", "holdings_reader"],
    },
)

E2E_ROLE_TOKENS: dict[str, str] = {
    "viewer": "tok_e2e_viewer_1",
    "viewer_1": "tok_e2e_viewer_1",
    "analyst": "tok_e2e_analyst_1",
    "analyst_1": "tok_e2e_analyst_1",
    "analyst_2": "tok_e2e_analyst_2",
    "approver": "tok_e2e_approver_1",
    "approver_1": "tok_e2e_approver_1",
    "approver_2": "tok_e2e_approver_2",
    "mixed_approver": "tok_e2e_mixed_approver",
}

_DEPS_CACHE_GETTERS: tuple[str, ...] = (
    "get_run_store",
    "get_taxonomy_store",
    "get_decision_store",
    "get_portfolio_store",
    "get_document_content_store",
    "get_registry",
    "get_engagement_store",
    "get_stream_store",
    "get_reporting_store",
    "get_topic_store",
)


def pytest_configure(config: pytest.Config) -> None:
    """Register StewardIQ E2E tier markers locally without editing pyproject.toml."""
    markers = (
        "e2e: StewardIQ opaque-box end-to-end test suite (excluded by -m 'not e2e')",
        "tier1: StewardIQ E2E Tier 1 — Feature Coverage (happy-path requirements)",
        "tier2: StewardIQ E2E Tier 2 — Boundary, Corner & Negative Governance Cases",
        "tier3: StewardIQ E2E Tier 3 — Cross-Feature Pairwise Integration Matrix",
        "tier4: StewardIQ E2E Tier 4 — Real-World Institutional Application Scenarios",
    )
    for marker in markers:
        config.addinivalue_line("markers", marker)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Ensure every test collected under e2e_stewardiq/ carries pytest.mark.e2e."""
    for item in items:
        item_path = Path(str(item.fspath))
        if "e2e_stewardiq" in item_path.parts:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(autouse=True)
def _signed_in_approver():
    """Neutralize parent backend/tests/conftest.py's autouse auth bypass locally.

    Every StewardIQ E2E API test MUST exercise genuine bearer-token RBAC and Four-Eyes
    checks rather than silently running as a hardcoded approver override.
    """
    yield


def _clear_runtime_caches() -> None:
    """Safely clear settings, auth user-file, and API dependency @lru_cache getters."""
    try:
        from arp.config import get_settings

        get_settings.cache_clear()
    except Exception:
        pass

    try:
        from arp.api.auth import load_users

        if hasattr(load_users, "cache_clear"):
            load_users.cache_clear()
    except Exception:
        pass

    try:
        from arp.api import deps

        for getter_name in _DEPS_CACHE_GETTERS:
            getter = getattr(deps, getter_name, None)
            if getter is not None and hasattr(getter, "cache_clear"):
                getter.cache_clear()
    except Exception:
        pass


@pytest.fixture
def e2e_users_file(tmp_path: Path) -> Path:
    """Write a temporary users.json with distinct viewer/analyst/approver principals."""
    users_path = tmp_path / "e2e_users.json"
    users_path.write_text(json.dumps({"users": list(E2E_USERS)}, indent=2), encoding="utf-8")
    return users_path


@pytest.fixture
def e2e_env(
    pg: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    e2e_users_file: Path,
) -> dict[str, Any]:
    """Configure isolated Postgres + local bearer-token auth environment for E2E tests."""
    runs_dir = tmp_path / "runs"
    engagements_dir = tmp_path / "engagements"
    streams_dir = tmp_path / "stewardship_streams"
    reports_dir = tmp_path / "reports"
    portfolios_dir = tmp_path / "portfolios"
    for directory in (runs_dir, engagements_dir, streams_dir, reports_dir, portfolios_dir):
        directory.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("ARP_AUTH_MODE", "local")
    monkeypatch.setenv("ARP_USERS_FILE", str(e2e_users_file))
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    monkeypatch.setenv("ARP_ENGAGEMENT_STORE", "postgres")
    monkeypatch.setenv("ARP_SKIP_CUTOVER_CHECK", "1")
    monkeypatch.setenv("ARP_RUNS_DIR", str(runs_dir))
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(engagements_dir))
    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(streams_dir))
    monkeypatch.setenv("ARP_REPORTS_DIR", str(reports_dir))
    monkeypatch.setenv("ARP_PORTFOLIOS_DIR", str(portfolios_dir))

    _clear_runtime_caches()
    env_info = {
        "dsn": pg,
        "users_file": e2e_users_file,
        "tmp_path": tmp_path,
        "runs_dir": runs_dir,
        "engagements_dir": engagements_dir,
        "streams_dir": streams_dir,
        "reports_dir": reports_dir,
        "portfolios_dir": portfolios_dir,
    }
    yield env_info
    _clear_runtime_caches()


@pytest.fixture
def api_client(e2e_env: dict[str, Any]) -> Callable[[str | None], Any]:
    """Return a factory `make_client(role_or_token)` producing FastAPI TestClients.

    Args passed to the returned factory:
    - `None`: unauthenticated client (no Authorization header).
    - Role alias (`viewer`, `analyst`, `analyst_2`, `approver`, `approver_1`,
      `approver_2`, `mixed_approver`) or raw bearer token string.
    """
    from fastapi.testclient import TestClient

    from arp.api.auth import authorize, current_user
    from arp.api.main import app

    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)
    created_clients: list[TestClient] = []

    def make_client(role_or_token: str | None = None) -> TestClient:
        headers: dict[str, str] = {}
        if role_or_token is not None:
            token = E2E_ROLE_TOKENS.get(role_or_token, role_or_token)
            headers["Authorization"] = f"Bearer {token}"
        client = TestClient(app, headers=headers)
        created_clients.append(client)
        return client

    yield make_client

    for client in created_clients:
        client.close()
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture
def db_engine(pg: str):
    """Yield a SQLAlchemy Engine bound to the isolated test Postgres database."""
    from sqlalchemy import create_engine

    engine = create_engine(pg)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def cli_runner(e2e_env: dict[str, Any]) -> Callable[..., Any]:
    """Return a callable invoking `arp` Typer CLI commands via `CliRunner`."""
    from typer.testing import CliRunner

    from arp.cli import app as arp_cli_app

    runner = CliRunner()

    def invoke(
        args: list[str],
        *,
        input_text: str | None = None,
        env: dict[str, str] | None = None,
    ) -> Any:
        return runner.invoke(arp_cli_app, args, input=input_text, env=env)

    return invoke
