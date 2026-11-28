"""Shared opaque-box fixtures and custom tier markers for the E2E roadmap suite."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

from arp.api import deps as api_deps
from arp.api.auth import authorize, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.engine import get_engine


def pytest_configure(config: pytest.Config) -> None:
    """Register Tier 1..4 markers without editing backend/pyproject.toml."""
    config.addinivalue_line("markers", "tier1: Tier 1 isolated happy-path feature coverage")
    config.addinivalue_line("markers", "tier2: Tier 2 boundary, negative, auth, and corner cases")
    config.addinivalue_line("markers", "tier3: Tier 3 cross-feature pairwise interactions")
    config.addinivalue_line("markers", "tier4: Tier 4 multi-feature real-world user scenarios")


def clear_runtime_caches() -> None:
    """Clear settings, DB engine, and cached FastAPI dependency factories."""
    get_settings.cache_clear()
    for attr in (
        "get_topic_store",
        "get_emerging_themes_scheduler",
        "get_signal_store",
        "get_light_scan_scheduler",
        "get_run_store",
        "get_taxonomy_store",
        "get_portfolio_store",
        "get_document_content_store",
        "get_registry",
        "get_edgar_source",
        "get_xbrl_source",
    ):
        fn = getattr(api_deps, attr, None)
        if fn is not None and hasattr(fn, "cache_clear"):
            fn.cache_clear()
    from arp.retrieval import rerank as rerank_mod

    rerank_mod._unavailable = False


def _dispose_cached_engines() -> None:
    """Dispose cached pooled engines before dropping temporary databases or schemas."""
    get_engine.cache_clear()


def _require_test_postgres_dsn() -> str:
    dsn = os.environ.get("ARP_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.fail("ARP_TEST_POSTGRES_DSN is required for E2E Postgres tests (never skip).", pytrace=False)
    return dsn


@dataclass
class StandInBox:
    """Writes offline stand-in JSON responses and reads `calls.jsonl`."""

    root: Path

    def write_model(self, model_name: str, payload: Any) -> Path:
        model_dir = self.root / "model"
        model_dir.mkdir(parents=True, exist_ok=True)
        path = model_dir / f"{model_name}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def read_calls(self, model_name: str | None = None) -> list[dict[str, Any]]:
        calls_path = self.root / "calls.jsonl"
        if not calls_path.exists():
            return []
        rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if model_name is None:
            return rows
        return [row for row in rows if row.get("name") == model_name]


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Path]]:
    """Redirect every ARP_*_DIR setting to `tmp_path` and strip real LLM API keys."""
    paths = {
        "runs_dir": tmp_path / "runs",
        "documents_dir": tmp_path / "documents",
        "document_store_dir": tmp_path / "document_store",
        "cache_dir": tmp_path / "cache",
        "taxonomies_dir": tmp_path / "taxonomies",
        "portfolios_dir": tmp_path / "portfolios",
        "schema_registry_dir": tmp_path / "schemas",
        "emerging_themes_state_dir": tmp_path / "emerging_themes_state",
        "blob_store_dir": tmp_path / "blobs",
        "scorecards_dir": tmp_path / "scorecards",
        "desk_uploads_dir": tmp_path / "desk_uploads",
        "xbrl_dir": tmp_path / "xbrl",
        "confidence_calibration_path": tmp_path / "scorecards" / "confidence_calibration.json",
    }
    env_map = {
        "ARP_RUNS_DIR": paths["runs_dir"],
        "ARP_DOCUMENTS_DIR": paths["documents_dir"],
        "ARP_DOCUMENT_STORE_DIR": paths["document_store_dir"],
        "ARP_CACHE_DIR": paths["cache_dir"],
        "ARP_TAXONOMIES_DIR": paths["taxonomies_dir"],
        "ARP_PORTFOLIOS_DIR": paths["portfolios_dir"],
        "ARP_SCHEMA_REGISTRY_DIR": paths["schema_registry_dir"],
        "ARP_EMERGING_THEMES_STATE_DIR": paths["emerging_themes_state_dir"],
        "ARP_BLOB_STORE_DIR": paths["blob_store_dir"],
        "ARP_SCORECARDS_DIR": paths["scorecards_dir"],
        "ARP_DESK_UPLOADS_DIR": paths["desk_uploads_dir"],
        "ARP_XBRL_DIR": paths["xbrl_dir"],
        "ARP_CONFIDENCE_CALIBRATION_PATH": paths["confidence_calibration_path"],
    }
    for key, val in env_map.items():
        monkeypatch.setenv(key, str(val))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ARP_GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ARP_STANDINS_DIR", raising=False)
    clear_runtime_caches()
    yield paths
    clear_runtime_caches()


@pytest.fixture
def standins_dir(isolated_env: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[StandInBox]:
    """Configure an isolated offline `ARP_STANDINS_DIR` with API keys unset."""
    root = tmp_path / "standins"
    (root / "model").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ARP_STANDINS_DIR", str(root))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ARP_GEMINI_API_KEY", raising=False)
    clear_runtime_caches()
    yield StandInBox(root=root)
    clear_runtime_caches()


@pytest.fixture
def isolated_pg_db(isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Create and drop an isolated per-test Postgres database with `pgvector`."""
    base_dsn = _require_test_postgres_dsn()
    db_name = f"arp_e2e_{uuid4().hex[:12]}"
    fresh_dsn = make_url(base_dsn).set(database=db_name).render_as_string(hide_password=False)
    admin_eng = create_engine(base_dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with admin_eng.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {db_name} WITH (FORCE)"))
            conn.execute(text(f"CREATE DATABASE {db_name}"))
        fresh_eng = create_engine(fresh_dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
        try:
            with fresh_eng.connect() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        finally:
            fresh_eng.dispose()

        monkeypatch.setenv("ARP_POSTGRES_DSN", fresh_dsn)
        clear_runtime_caches()
        yield fresh_dsn
    finally:
        with suppress(Exception):
            get_engine(fresh_dsn).dispose()
        _dispose_cached_engines()
        clear_runtime_caches()
        with admin_eng.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {db_name} WITH (FORCE)"))
        admin_eng.dispose()


@pytest.fixture
def isolated_pg_schema(isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str]]:
    """Create and drop an isolated per-test Postgres schema (`search_path=<schema>,public`)."""
    base_dsn = _require_test_postgres_dsn()
    schema_name = f"e2e_{uuid4().hex[:12]}"
    url = make_url(base_dsn)
    existing_query = dict(url.query)
    existing_query["options"] = f"-csearch_path={schema_name},public"
    base_without_query = url.set(query={}).render_as_string(hide_password=False)
    query_str = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in existing_query.items())
    schema_dsn = f"{base_without_query}?{query_str}"

    admin_eng = create_engine(base_dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with admin_eng.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text(f"CREATE SCHEMA {schema_name}"))
        monkeypatch.setenv("ARP_POSTGRES_DSN", schema_dsn)
        clear_runtime_caches()
        yield schema_dsn, schema_name
    finally:
        with suppress(Exception):
            get_engine(schema_dsn).dispose()
        _dispose_cached_engines()
        clear_runtime_caches()
        with admin_eng.connect() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
        admin_eng.dispose()


@pytest.fixture
def set_principal() -> Iterator[Callable[[str, str, str], Principal]]:
    """Switch the active FastAPI `current_user` while enforcing real `authorize`/`require_role`."""
    saved_authorize = app.dependency_overrides.get(authorize)
    saved_current_user = app.dependency_overrides.get(current_user)

    def _apply(role: str = "analyst", user_id: str = "alice", name: str = "Alice") -> Principal:
        principal = Principal(user_id=user_id, name=name, role=role)
        app.dependency_overrides.pop(authorize, None)
        app.dependency_overrides[current_user] = lambda: principal
        return principal

    yield _apply
    if saved_authorize is not None:
        app.dependency_overrides[authorize] = saved_authorize
    else:
        app.dependency_overrides.pop(authorize, None)
    if saved_current_user is not None:
        app.dependency_overrides[current_user] = saved_current_user
    else:
        app.dependency_overrides.pop(current_user, None)


@pytest.fixture
def clear_auth(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], None]]:
    """Disable auth overrides and force `ARP_AUTH_MODE=local` to exercise real 401 responses."""
    saved_authorize = app.dependency_overrides.get(authorize)
    saved_current_user = app.dependency_overrides.get(current_user)

    def _apply() -> None:
        app.dependency_overrides.pop(authorize, None)
        app.dependency_overrides.pop(current_user, None)
        monkeypatch.setenv("ARP_AUTH_MODE", "local")
        clear_runtime_caches()

    yield _apply
    if saved_authorize is not None:
        app.dependency_overrides[authorize] = saved_authorize
    else:
        app.dependency_overrides.pop(authorize, None)
    if saved_current_user is not None:
        app.dependency_overrides[current_user] = saved_current_user
    else:
        app.dependency_overrides.pop(current_user, None)
    clear_runtime_caches()


@pytest.fixture
def api_client() -> Iterator[TestClient]:
    """FastAPI TestClient without lifespan overhead for read/CRUD contract tests."""
    yield TestClient(app)


@pytest.fixture
def live_api_client(isolated_pg_db: str) -> Iterator[TestClient]:
    """FastAPI TestClient with active lifespan/event-loop against an initialized isolated DB."""
    from arp.db.postgres_schema import ensure_schema

    ensure_schema(isolated_pg_db)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def run_cli() -> Callable[..., Any]:
    """Invoke the real root Typer CLI `arp.cli:app` via `CliRunner`."""
    from arp.cli import app as cli_app

    runner = CliRunner()

    def _invoke(*args: str, env: dict[str, str] | None = None):
        return runner.invoke(cli_app, list(args), env=env)

    return _invoke
