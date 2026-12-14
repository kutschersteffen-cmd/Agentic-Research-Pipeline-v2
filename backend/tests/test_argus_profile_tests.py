"""Testing a profile from the app (spec argus-bench slice 2): POST/GET /api/argus/profiles/{name}/test."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.profiles import ProfileStore, standard_settings
from arp.argus_bench import bench, profile_test
from arp.argus_bench.profile_test import NAMESPACE, ProfileTestStore, run_profile_test
from arp.config import Settings, get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.ingestion import local_files
from arp.runtime import job_handlers
from tests.job_helpers import jobs

SPAN = "Acme commits to reducing absolute greenhouse gas emissions by 40% by 2033."
FEW = standard_settings().model_copy(update={"passages_per_field": 1}).model_dump()


@pytest.fixture
def settings(tmp_path, pg, monkeypatch):
    docs = tmp_path / "set" / "documents" / "acme"
    docs.mkdir(parents=True)
    (docs / "report.txt").write_text(SPAN)
    cases = tmp_path / "set" / "cases.json"
    cases.write_text(json.dumps([{"case_id": "c1", "schema_id": "transition_plan_indicators", "field_id": "tp_a_headline_1",
                                  "company_id": "acme", "document": "report.txt", "gold": [{"span_text": SPAN}]}]))
    monkeypatch.setattr(local_files, "parse_file_to_text_with_pages", lambda p: (p.read_text(), [0], []))
    monkeypatch.setattr(bench, "_warm_parser", lambda: None)
    monkeypatch.setattr(bench, "_warm_embedder", lambda: None)
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg,
                    hybrid_retrieval_enabled=False, rerank_enabled=False, argus_bench_cases=cases)


@pytest.fixture
def client(settings, monkeypatch):
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "true")  # no worker: the API runs the jobs it queues
    get_settings.cache_clear()
    app.dependency_overrides[settings_dep] = lambda: settings
    c = TestClient(app)
    assert c.post("/api/argus/profiles", json={"name": "Few", "settings": FEW}).status_code == 201
    yield c
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def _wait(client, name):
    for _ in range(180):
        body = client.get(f"/api/argus/profiles/{name}/test").json()
        if body["profile"]["status"] != "running":
            return body
        time.sleep(0.5)
    raise AssertionError("the test did not finish")


def test_a_test_runs_in_the_background_and_stores_its_report(client):  # AC-17, AC-18, AC-19
    started = client.post("/api/argus/profiles/Few/test")
    assert started.status_code == 202 and (started.json()["status"], started.json()["profile"]) == ("running", "Few")
    body = _wait(client, "Few")
    assert body["standard"] is None
    assert (body["profile"]["status"], body["profile"]["report"]["k"], body["profile"]["report"]["profile"]) == ("done", 1, "Few")
    assert body["profile"]["finished_at"]
    client.post("/api/argus/profiles/Standard/test")
    _wait(client, "Standard")
    few, standard = (client.get(f"/api/argus/profiles/{n}/test").json() for n in ("Few", "Standard"))
    assert (few["standard"]["profile"], few["standard"]["status"], few["profile"]["profile"]) == ("Standard", "done", "Few")
    assert standard["standard"] == standard["profile"]
    client.put("/api/argus/profiles/Few/default")
    assert client.get("/api/argus/profiles/Standard/test").json()["standard"]["profile"] == "Few"


def test_an_unknown_profile_is_404_on_both_routes(client):  # AC-20
    for call in (client.post, client.get):
        r = call("/api/argus/profiles/Nope/test")
        assert (r.status_code, r.json()["detail"]) == (404, "Profile not found")


def _seed(settings, started_at):
    JsonDocumentRepo(settings.postgres_dsn, NAMESPACE).put("Few", {"profile": "Few", "status": "running", "started_at": started_at,
                                                                  "finished_at": None, "report": None, "error": None})


def test_a_post_while_a_test_runs_changes_nothing_and_queues_no_job(client, settings):  # AC-21
    seeded = datetime.now(UTC).isoformat()
    _seed(settings, seeded)
    r = client.post("/api/argus/profiles/Few/test")
    assert (r.status_code, r.json()["status"], r.json()["started_at"]) == (202, "running", seeded)
    assert jobs(settings.postgres_dsn, "kind = 'profile_test'") == []


def test_a_test_whose_job_was_given_up_reads_as_interrupted_and_a_post_starts_a_new_one(client, settings):  # AC-22, AC-73
    seeded = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    _seed(settings, seeded)
    assert client.get("/api/argus/profiles/Few/test").json()["profile"]["status"] == "running"  # no read-side staleness
    job_handlers.profile_test_gave_up({"name": "Few", "started_at": seeded}, "interrupted")  # the kind's on_fail
    got = client.get("/api/argus/profiles/Few/test").json()["profile"]
    assert (got["status"], got["error"]) == ("failed", "The test was interrupted.")
    assert client.post("/api/argus/profiles/Few/test").json()["status"] == "running"
    assert [j["kind"] for j in jobs(settings.postgres_dsn, "kind = 'profile_test'")] == ["profile_test"]


def test_a_test_job_that_is_given_up_writes_over_no_newer_test(client, settings):  # AC-74
    seeded = datetime.now(UTC).isoformat()
    _seed(settings, seeded)
    job_handlers.profile_test_gave_up({"name": "Few", "started_at": "2020-01-01T00:00:00+00:00"}, "interrupted")
    assert client.get("/api/argus/profiles/Few/test").json()["profile"]["status"] == "running"


def test_a_failing_test_is_stored_with_the_exception(settings):  # AC-23
    tests = ProfileTestStore(settings.postgres_dsn)
    test, _ = tests.start("Few")
    run_profile_test("Few", standard_settings(), test.started_at, settings.model_copy(update={"argus_bench_cases": settings.argus_bench_cases.parent / "nope.json"}))
    stored = tests.read("Few")
    assert (stored.status, stored.report) == ("failed", None) and stored.error.startswith("FileNotFoundError:")


def test_a_viewer_reads_but_does_not_start_a_test(client):  # AC-24
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert client.post("/api/argus/profiles/Few/test").status_code == 403
    assert client.get("/api/argus/profiles/Few/test").status_code == 200


def test_deleting_a_profile_deletes_its_test(client):  # AC-25
    client.post("/api/argus/profiles/Few/test")
    _wait(client, "Few")
    assert client.delete("/api/argus/profiles/Few").status_code == 204
    assert client.post("/api/argus/profiles", json={"name": "Few", "settings": FEW}).status_code == 201
    assert client.get("/api/argus/profiles/Few/test").json()["profile"] is None


def test_a_thread_that_ends_after_its_profile_was_deleted_writes_nothing(settings):
    tests = ProfileTestStore(settings.postgres_dsn)
    test, _ = tests.start("Few")
    tests.delete("Few")
    assert tests.finish("Few", test.started_at, error="late") is False and tests.read("Few") is None


def test_the_default_cases_file_and_documents_resolve_from_the_package(settings):
    assert profile_test.DEFAULT_CASES.name == "cases.json" and profile_test.DEFAULT_CASES.is_file()
    assert ProfileStore(settings.postgres_dsn).default().name == "Standard"


def test_a_post_that_loses_the_race_with_a_delete_leaves_no_test(client, settings, monkeypatch):
    real, calls = ProfileStore.get, []

    def get(self, name):  # the profile is there for the router's check and gone after the start
        calls.append(name)
        return real(self, name) if len(calls) == 1 else None

    monkeypatch.setattr(ProfileStore, "get", get)
    r = client.post("/api/argus/profiles/Few/test")
    assert (r.status_code, r.json()["detail"]) == (404, "Profile not found")
    assert jobs(settings.postgres_dsn, "kind = 'profile_test'") == []
    assert ProfileTestStore(settings.postgres_dsn).read("Few") is None


def test_profile_tests_run_one_at_a_time(settings, monkeypatch):
    import threading

    running, peak, lock = 0, 0, threading.Lock()

    def bench_one(name, profile, settings):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.1)
        with lock:
            running -= 1
        raise RuntimeError("stop")

    monkeypatch.setattr(profile_test, "_bench_one", bench_one)
    tests = ProfileTestStore(settings.postgres_dsn)
    threads = []
    for name in ("A", "B", "C"):
        test, _ = tests.start(name)
        threads.append(threading.Thread(target=run_profile_test, args=(name, standard_settings(), test.started_at, settings)))
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak == 1 and [tests.read(n).status for n in ("A", "B", "C")] == ["failed"] * 3
