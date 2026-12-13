"""`GET /api/argus/overview` (spec desk-uploads-ledger, slice 3): runs, flows, recent Desk chats and the default profile in one call."""

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_flow_store, get_run_store, settings_dep
from arp.api.main import app
from arp.argus.flows import FlowStore
from arp.argus.profiles import ProfileStore, standard_settings
from arp.config import Settings
from arp.db import models as m
from arp.db.session import transaction
from arp.schemas.common import RunManifest
from arp.storage.run_store import RunStore

ALICE = Principal(user_id="alice", name="Alice", role="analyst")


@pytest.fixture
def env(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)
    store = RunStore(pg, tmp_path / "runs")
    flows = FlowStore(pg, tmp_path / "flows")
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_run_store] = lambda: store
    app.dependency_overrides[get_flow_store] = lambda: flows
    app.dependency_overrides[current_user] = lambda: ALICE
    with transaction(pg) as s:
        s.add_all([m.DeskChat(owner_id="alice", title=f"Chat {i}") for i in range(1, 7)])
    yield TestClient(app), store, flows, pg
    for dep in (settings_dep, get_run_store, get_flow_store, current_user):
        app.dependency_overrides.pop(dep, None)


def test_overview_holds_what_the_page_used_to_read_in_three_calls(env):  # AC-37
    http, store, flows, pg = env
    for run_id in ("R1", "R2"):
        store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", created_at=f"2026-12-0{run_id[1]}T00:00:00+00:00", company_count=1))
    flows.create(ALICE)
    ProfileStore(pg).create("Deep", standard_settings())
    ProfileStore(pg).make_default("Deep")

    body = http.get("/api/argus/overview").json()

    assert [c["title"] for c in body["recent_chats"]] == [f"Chat {i}" for i in (6, 5, 4, 3, 2)]
    assert body["recent_chats"][0].keys() == {"chat_id", "title", "updated_at", "turns"}
    assert body["runs"] == http.get("/api/argus/runs", params={"limit": 200}).json()["runs"] and len(body["runs"]) == 2
    assert body["flows"] == http.get("/api/argus/flows").json()["flows"] and len(body["flows"]) == 1
    assert body["profile"] == {"name": "Deep"}


def test_a_viewer_has_no_chats_and_the_standard_profile(env):  # AC-38
    http, *_ = env
    app.dependency_overrides[current_user] = lambda: Principal(user_id="vic", name="Vic", role="viewer")
    body = http.get("/api/argus/overview").json()
    assert body["recent_chats"] == [] and body["profile"] == {"name": "Standard"}


def test_another_users_chats_are_not_listed(env):  # AC-38b
    http, *_ = env
    app.dependency_overrides[current_user] = lambda: Principal(user_id="bob", name="Bob", role="analyst")
    assert http.get("/api/argus/overview").json()["recent_chats"] == []
