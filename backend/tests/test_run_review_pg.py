"""The run review agent, slice 1 (spec run-review-agent): facts, checked suggestions, their actions, the stored review and
its three routes, with the model stand-in."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app
from arp.argus.profiles import ProfileStore, standard_settings
from arp.config import Settings, get_settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.run_review.agent import SuggestionDraft, build_prompt, check_drafts
from arp.run_review.facts import PROMPT_FACTS_LIMIT, Fact, FactSet, _bounded
from arp.run_review.store import NAMESPACE
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.storage.run_store import RunStore
from tests.run_review_support import (
    ANALYST,
    RUN,
    VIEWER,
    minutes_ago,
    model_calls,
    prompt_of,
    save_schema,
    seed_flow,
    seed_run,
    settings_draft,
    standin,
)

pytestmark = pytest.mark.usefixtures("pg")
URL = f"/api/runs/{RUN}/review-suggestions"


@pytest.fixture
def day(monkeypatch):
    """The review's Berlin date, with the store's clock frozen so a midnight between test and code cannot split them."""
    now = datetime.now(UTC)
    monkeypatch.setattr("arp.run_review.store.now_iso", lambda: now.isoformat())
    return now.astimezone(ZoneInfo("Europe/Berlin")).date().isoformat()


class Env:
    def __init__(self, client, rs, settings, folder, schema, keys, dsn):
        self.client, self.rs, self.settings, self.folder, self.schema, self.keys, self.dsn = client, rs, settings, folder, schema, keys, dsn

    def standin(self, *drafts, **entry):
        standin(self.folder, *drafts, **entry)

    def as_(self, principal):
        app.dependency_overrides[current_user] = lambda: principal

    def review(self, *drafts, **entry) -> dict:
        """Stand-in with `drafts`, POST as analyst, wait for done."""
        self.standin(*drafts, **entry)
        self.as_(ANALYST)
        assert self.client.post(URL).status_code == 202
        return self.wait()

    def wait(self, url: str = URL) -> dict:
        for _ in range(300):
            body = self.client.get(url).json()
            if body["status"] != "running":
                return body
            time.sleep(0.1)
        raise AssertionError("the review did not finish")


@pytest.fixture
def env(tmp_path, pg, monkeypatch):
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "true")  # no worker: the API runs the jobs it queues
    get_settings.cache_clear()
    rs = RunStore(pg, tmp_path / "runs")
    folder = tmp_path / "standins"
    folder.mkdir()
    settings = Settings(runs_dir=tmp_path / "runs", postgres_dsn=pg, standins_dir=folder, second_review_sample_rate=0.0,
                        anthropic_api_key="")
    schema = save_schema(pg, "sch_run_review")
    keys = seed_run(rs, schema)
    seed_flow(pg, tmp_path / "runs")
    app.dependency_overrides[get_run_store] = lambda: rs
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: ANALYST
    with TestClient(app) as client:
        yield Env(client, rs, settings, folder, schema, keys, pg)
    for dep in (get_run_store, settings_dep, current_user):
        app.dependency_overrides.pop(dep, None)
    get_settings.cache_clear()


def test_a_run_without_a_review_reads_none_with_its_costs_by_stage(env):  # AC-1, AC-2, AC-39b
    body = env.client.get(URL).json()
    assert (body["status"], body["suggestions"]) == ("none", [])
    assert [(x["label"], x["count"]) for x in body["looked_at"]] == [
        ("Values", 0), ("Review decisions", 0), ("Notes from reviewers", 0), ("Model calls", 0), ("Failed company stages", 0),
        ("Earlier runs with the same schema", 0)]
    rows = {x["stage"]: x for x in body["cost_by_stage"]}
    assert list(rows) == ["read", "find", "extract", "check", "combine"]
    assert [x["label"] for x in rows.values()] == ["Reading", "Finding", "Extracting", "Checking", "Combining"]
    assert rows["extract"] == {"stage": "extract", "label": "Extracting", "cost_usd": 0.3, "calls": 2, "seconds": 4}
    assert (rows["check"]["cost_usd"], rows["check"]["calls"], rows["check"]["seconds"]) == (0.1, 1, 1)
    assert [rows[s]["calls"] for s in ("read", "find", "combine")] == [0, 0, 0]


def test_unknown_run_finished_run_and_role(env):  # AC-3, AC-4, AC-5
    for call in (env.client.get, env.client.post):
        r = call("/api/runs/X/review-suggestions")
        assert (r.status_code, r.json()["detail"]) == (404, "Run not found")
    env.rs.save_manifest(RunManifest(run_id="busy", run_type="extraction", status=JobStatus.RUNNING))
    r = env.client.post("/api/runs/busy/review-suggestions")
    assert (r.status_code, r.json()["detail"]) == (409, "Only a finished extraction run can be reviewed.")
    env.as_(VIEWER)
    assert env.client.post(URL).status_code == 403
    assert env.client.get(URL).json()["status"] == "none"


def test_a_settings_suggestion_becomes_a_profile_action(env, day):  # AC-6, AC-7, AC-9, AC-10, AC-39
    before = [p.name for p in ProfileStore(env.dsn).list()]
    env.standin(settings_draft())
    env.as_(ANALYST)
    started = env.client.post(URL)
    assert (started.status_code, started.json()["status"]) == (202, "running")
    body = env.wait()
    assert body["status"] == "done" and len(body["suggestions"]) == 1
    s = body["suggestions"][0]
    assert (s["id"], s["kind"], s["state"]) == ("s1", "settings", "open")
    assert (s["action"]["method"], s["action"]["path"]) == ("POST", "/api/argus/profiles")
    name = f"Standard · review {day}"
    assert (s["action"]["body"]["name"], s["action"]["label"]) == (name, f"Create profile {name}")
    expected = standard_settings().model_dump() | {"passages_per_field": 4}
    assert s["action"]["body"]["settings"] == expected
    assert s["evidence"] == [{"id": "stage:check:cost", "text": "Checking: $0.10 in 1 calls, 1 s, 1 failed calls, 0 fallbacks", "href": None}]
    assert [x["count"] for x in body["looked_at"]] == [4, 2, 1, 3, 1, 0]
    assert [p.name for p in ProfileStore(env.dsn).list()] == before  # nothing created (AC-9)


def test_the_profile_name_gets_a_number_when_taken(env, day):  # AC-8
    store = ProfileStore(env.dsn)
    store.create(f"Standard · review {day}", standard_settings())
    body = env.review(settings_draft())
    assert body["suggestions"][0]["action"]["body"]["name"] == f"Standard · review {day} 2"


@pytest.mark.parametrize(("cited", "href", "texts"), [
    (["field:f2:not_reported"], None, ["Scope 2: not reported for 2 of 2 companies"]),
    (["run:values", "run:cost_limit"], None, ["4 values in 2 companies; 2 not reported, 0 waiting for review", "Cost $0.40 of a $25.00 limit"]),
    (["company:b:failed", "company:b:no_document"], "#/argus/inspector/R/b", ["Beta: extract failed: timeout", "Beta: no document was read"]),
])
def test_evidence_texts(env, cited, href, texts):  # AC-11, AC-13, AC-29a
    body = env.review(settings_draft(evidence=cited))
    assert [e["text"] for e in body["suggestions"][0]["evidence"]] == texts
    assert {e["href"] for e in body["suggestions"][0]["evidence"]} == {href}


def test_a_reviewer_note_links_to_its_item(env):  # AC-12
    body = env.review(settings_draft(evidence=["note:1"]))
    assert body["suggestions"][0]["evidence"] == [
        {"id": "note:1", "text": 'Alpha · Scope 1, reject: "wrong year"', "href": f"#/argus/review/R/{env.keys['a']}"}]


def test_the_prompt_has_exactly_the_facts_of_the_run(env):  # AC-37
    env.review(settings_draft())
    import re
    ids = set(re.findall(r'"id": "([^"]+)"', prompt_of(env.folder)))
    assert ids == {"run:values", "run:settings", "run:cost_limit", "field:f2:not_reported", "field:f1:decisions", "note:1",
                   "company:b:failed", "company:b:no_document", "stage:extract:cost", "stage:check:cost"}


def test_drafts_that_fail_a_check_are_dropped_and_counted(env):  # AC-14..18, AC-22, AC-24, AC-25, AC-28
    other = settings_draft(settings={"passages_per_field": 5})
    cases = [
        ([settings_draft(evidence=["nope"]), settings_draft(evidence=[]), settings_draft()], 1, 2),  # AC-14
        ([settings_draft(), other], 1, 1),  # AC-15
        ([settings_draft(settings={"run_review": False})], 0, 1),  # AC-16
        ([settings_draft(settings={"passages_per_field": 999})], 0, 1),  # AC-17
        ([settings_draft(settings=standard_settings().model_dump(exclude={"run_review"}))], 0, 1),  # AC-18
        ([{"kind": "definition", "title": "t", "why": "w", "evidence": ["run:values"], "expected_effect": "e", "field_id": "zz",
           "definition": {"description": "x"}}], 0, 1),  # AC-22
        ([{"kind": "fields", "title": "t", "why": "w", "evidence": ["run:values"], "expected_effect": "e", "remove_fields": ["f1", "f2"]}], 0, 1),  # AC-24
        ([{"kind": "fields", "title": "t", "why": "w", "evidence": ["run:values"], "expected_effect": "e",
           "add_fields": [{"name": "scope 1", "description": "d", "data_type": "number", "extraction_instructions": "i"}]}], 0, 1),  # AC-25
    ]
    for drafts, kept, dropped in cases:
        body = env.review(*drafts)
        assert (len(body["suggestions"]), body["dropped"]) == (kept, dropped), drafts


def test_seven_drafts_keep_five_and_stop_checking(env):  # AC-19
    def d(kind, **over):
        return {"kind": kind, "title": kind, "why": "w", "evidence": ["run:values"], "expected_effect": "e"} | over
    fields = d("fields", remove_fields=["f2"])
    drafts = [settings_draft(), fields, d("definition", field_id="f1", definition={"description": "one"}),
              d("fields", remove_fields=["f1"]), d("definition", field_id="f2", definition={"description": "two"}),
              d("documents", company_key="a"), d("documents", company_key="b")]
    body = env.review(*drafts)
    assert [(s["id"], s["kind"]) for s in body["suggestions"]] == [
        ("s1", "settings"), ("s2", "fields"), ("s3", "definition"), ("s4", "definition"), ("s5", "documents")]
    assert body["dropped"] == 1


def test_a_definition_suggestion_saves_a_new_schema_version_only_on_the_click(env):  # AC-20, AC-21, AC-57
    draft = {"kind": "definition", "title": "t", "why": "w", "evidence": ["run:values"], "expected_effect": "e", "field_id": "f1",
             "definition": {"extraction_instructions": "Use the reporting year only."}}
    body = env.review(draft)
    action = body["suggestions"][0]["action"]
    assert (action["path"], action["label"]) == ("/api/extraction/schemas?base_version=1", "Save schema version 2")
    fields = {f["field_id"]: f for f in action["body"]["fields"]}
    assert (fields["f1"]["extraction_instructions"], fields["f1"]["version"], fields["f1"]["status"]) == ("Use the reporting year only.", 2, "draft")
    assert fields["f2"] == env.schema.fields[1].model_dump(mode="json")
    assert SchemaRegistry(env.dsn).get(env.schema.schema_id).version == 1  # the review changed nothing
    assert env.client.post(action["path"], json=action["body"]).status_code == 200
    registry = SchemaRegistry(env.dsn)
    assert registry.get(env.schema.schema_id).version == 2
    assert registry.get(env.schema.schema_id).fields[0].extraction_instructions == "Use the reporting year only."
    assert registry.get(env.schema.schema_id, 1).fields[0].extraction_instructions == "Find scope 1"


def test_a_fields_suggestion_removes_and_adds_fields(env):  # AC-23
    new = {"name": "Scope 3", "description": "d", "data_type": "number", "unit": "tCO2e", "extraction_instructions": "i",
           "seed_keywords": ["scope 3"]}
    body = env.review({"kind": "fields", "title": "t", "why": "w", "evidence": ["run:values"], "expected_effect": "e",
                       "remove_fields": ["f2"], "add_fields": [new]})
    fields = body["suggestions"][0]["action"]["body"]["fields"]
    assert [f["name"] for f in fields] == ["Scope 1", "Scope 3"]
    assert fields[1]["field_id"] not in ("f1", "f2") and (fields[1]["version"], fields[1]["status"]) == (1, "draft")


@pytest.mark.parametrize("source", ["filings", "upload"])
def test_a_documents_suggestion_searches_or_links(env, tmp_path, source):  # AC-26, AC-27
    from arp.argus.flows import FlowStore
    store = FlowStore(env.dsn, tmp_path / "runs" / "_flows")
    flow = next(f for f in store.list() if f.run_id == RUN)
    store.update(flow.flow_id, lambda f: setattr(f, "source", source))
    body = env.review({"kind": "documents", "title": "t", "why": "w", "evidence": ["company:b:no_document"], "expected_effect": "e",
                       "company_key": "b"})
    expected = ({"label": "Search documents for Beta", "method": "POST", "path": f"/api/argus/flows/{flow.flow_id}/documents/find",
                 "body": {"company_id": "b"}} if source == "filings" else
                {"label": "Open documents of this extraction", "method": "LINK", "path": f"#/argus/{flow.flow_id}/2", "body": None})
    assert body["suggestions"][0]["action"] == expected


def test_a_run_that_belongs_to_no_flow_gets_no_documents_suggestion(env, tmp_path):  # AC-28
    seed_run(env.rs, env.schema, "R2", trace=False)
    env.standin({"kind": "documents", "title": "t", "why": "w", "evidence": ["run:values"], "expected_effect": "e", "company_key": "b"})
    assert env.client.post("/api/runs/R2/review-suggestions").status_code == 202
    body = env.wait("/api/runs/R2/review-suggestions")
    assert (body["suggestions"], body["dropped"]) == ([], 1)


def test_a_model_failure_is_a_failed_review(env):  # AC-29
    env.standin(error="boom")
    (env.folder / "model" / "RunReviewDrafts.json").write_text('{"error": "boom"}')
    env.as_(ANALYST)
    env.client.post(URL)
    body = env.wait()
    assert (body["status"], body["error"], body["suggestions"]) == ("failed", "The model could not answer: RuntimeError", [])


def test_two_posts_start_one_review(env):  # AC-30
    env.standin(settings_draft(), delay_seconds=2)
    assert env.client.post(URL).status_code == 202
    time.sleep(0.5)
    assert env.client.post(URL).status_code == 202
    assert env.wait()["status"] == "done"
    assert model_calls(env.folder) == 1


def test_a_review_whose_job_was_given_up_reads_failed_and_the_next_post_replaces_it(env):  # AC-31, AC-31b
    from arp.run_review.store import ReviewStore

    doc = {"run_id": RUN, "status": "running", "started_at": minutes_ago(16), "suggestions": []}
    JsonDocumentRepo(env.dsn, NAMESPACE).put(RUN, doc)
    assert ReviewStore(env.dsn).fail_running(RUN)  # what the kind's on_fail does
    body = env.client.get(URL).json()
    assert (body["status"], body["error"]) == ("failed", "The review was interrupted.")
    env.standin(settings_draft())
    posted = env.client.post(URL)
    assert posted.status_code == 202 and posted.json()["status"] == "running"
    assert posted.json()["started_at"] > minutes_ago(1)
    assert env.wait()["status"] == "done"


def test_a_running_review_with_a_live_job_reads_running_however_old(env):  # AC-63
    from sqlalchemy import create_engine, text

    from arp.job_runtime.jobs import enqueue
    from arp.run_review.store import INTERRUPTED

    JsonDocumentRepo(env.dsn, NAMESPACE).put(RUN, {"run_id": RUN, "status": "running", "started_at": minutes_ago(16), "suggestions": []})
    job_id = enqueue(env.dsn, "run_review", {"run_id": RUN})
    with create_engine(env.dsn).begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'running', lease_expires_at = now() + interval '1 minute' WHERE id = :id"), {"id": job_id})
    body = env.client.get(URL).json()
    assert (body["status"], body["error"]) == ("running", None)
    assert INTERRUPTED == "The review was interrupted."


def test_a_person_applies_or_dismisses_a_suggestion_once(env):  # AC-32..36
    env.review(settings_draft())
    env.as_(VIEWER)
    assert env.client.patch(f"{URL}/s1", json={"state": "dismissed"}).status_code == 403  # AC-35
    env.as_(ANALYST)
    r = env.client.patch(f"{URL}/s1", json={"state": "applied"})
    assert r.status_code == 200 and (r.json()["state"], r.json()["state_by"]) == ("applied", "Ana") and r.json()["state_at"]
    assert env.client.get(URL).json()["suggestions"][0]["state"] == "applied"
    r = env.client.patch(f"{URL}/s1", json={"state": "dismissed"})
    assert (r.status_code, r.json()["detail"]) == (409, "This suggestion was already applied.")
    assert env.client.patch(f"{URL}/s9", json={"state": "dismissed"}).status_code == 404
    env.client.post(URL)
    assert env.wait()["suggestions"][0]["state"] == "open"  # a new review replaces the old one


def test_only_the_three_newest_earlier_runs_of_the_schema_are_facts(env):  # AC-38
    for n in range(1, 5):
        seed_run(env.rs, env.schema, f"E{n}", created_at=f"2026-12-0{n}T00:00:00+00:00", trace=False, with_decisions=False)
    env.review(settings_draft())
    prompt = prompt_of(env.folder)
    assert all(f"earlier:E{n}:f2" in prompt for n in (4, 3, 2)) and "earlier:E1:" not in prompt
    assert env.client.get(URL).json()["looked_at"][5] == {"label": "Earlier runs with the same schema", "count": 3}


def test_the_agent_is_in_the_register(env):  # AC-41
    agents = env.client.get("/api/agents").json()
    assert [a["id"] for a in agents] == ["ask_arp", "explore", "plan_drafter", "present", "quant_loop", "research_desk", "run_review", "turn_router"]
    row = next(a for a in agents if a["id"] == "run_review")
    assert (row["name"], row["routes"], row["output_models"], row["capabilities"], row["human_gate"]) == (
        "Run review", ["POST /api/runs/{run_id}/review-suggestions"], ["RunReviewDrafts"], [], "accept")


def test_the_prompt_is_bounded_and_a_left_out_fact_cannot_be_cited(env):  # AC-40
    facts = [Fact(id=f"field:f{n}:not_reported", text="x" * 300) for n in range(400)]
    kept = _bounded(facts)
    assert 0 < len(kept) < 400 and sum(len(f.text) + len(f.id) for f in kept) <= PROMPT_FACTS_LIMIT
    schema = DataPointSchema(name="Big", fields=[
        FieldDefinition(name=f"Field {n}", description="d" * 900, data_type=FieldDataType.NUMBER,
                        extraction_instructions="i" * 900, seed_keywords=[f"k{i}" * 20 for i in range(30)]) for n in range(500)])
    prompt = build_prompt(FactSet(kept), schema, [])
    assert len(prompt) <= 160_000
    ctx = type("C", (), {"facts": FactSet(kept)})()
    left_out = SuggestionDraft(kind="settings", title="t", why="w", evidence=[facts[-1].id], expected_effect="e",
                               settings={"passages_per_field": 4})
    assert check_drafts(ctx, [left_out]) == ([], 1)


def test_an_old_job_cannot_overwrite_a_newer_review(env):
    from arp.run_review.store import ReviewStore, StoredReview
    store = ReviewStore(env.dsn)
    old, _ = store.start(RUN)
    again, started = store.start(RUN)
    assert not started and again.started_at == old.started_at  # a running review is not replaced by a POST
    assert store.fail_running(RUN)  # its job was given up
    new, started = store.start(RUN)
    assert started and new.started_at != old.started_at
    store.finish(StoredReview(run_id=RUN, status="done", started_at=old.started_at, suggestions=[]))
    assert store.read(RUN).status == "running" and store.read(RUN).started_at == new.started_at


def test_the_sweep_fails_an_old_review_no_job_names_even_without_a_time_zone(env):
    from arp.run_review.store import ReviewStore

    JsonDocumentRepo(env.dsn, NAMESPACE).put(RUN, {"run_id": RUN, "status": "running", "started_at": "2020-01-01T00:00:00"})
    assert ReviewStore(env.dsn).sweep() == 1
    assert env.client.get(URL).json()["status"] == "failed"


def test_a_settings_draft_naming_an_unknown_model_is_dropped(env):
    assert env.review(settings_draft(settings={"model": "gpt-invented-9"}))["suggestions"] == []
    body = env.review(settings_draft(settings={"model": env.settings.llm_verifier_model}))
    assert body["dropped"] == 1  # the verifier's model is configured, but the extractor must differ from the verifier
    known = env.review(settings_draft(settings={"model": "gemini-3.8-flash"}))
    assert known["suggestions"][0]["action"]["body"]["settings"]["model"] == "gemini-3.8-flash"
    assert env.review(settings_draft(settings={"model": None, "passages_per_field": 5}))["suggestions"][0]["action"]["body"]["settings"]["model"] is None
