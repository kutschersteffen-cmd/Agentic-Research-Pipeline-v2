"""argus-projects slice 5, over HTTP: the workbench's dry run of two variants, its rows and adopt (AC-62 to AC-75, AC-83).
The two trial runs are queued, not executed; the tests write the rows a finished run would hold."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import Principal, current_user
from arp.api.routers import argus, argus_project_workbench, argus_projects, extraction, review
from arp.config import Settings
from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ProjectPatch, ReviewRules
from arp.extraction.reference_cases import add_case
from arp.job_runtime.job_manager import JobManager
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.datapoints import (
    CheckConfig,
    DataPointSchema,
    DerivedRule,
    FieldDataType,
    FieldDefinition,
    FieldStatus,
    SchemaRef,
)

ROLE = {"role": "analyst"}
PROJECT = "esg"
SCHEMA = "esg__sch"
URL = f"/api/argus/projects/{PROJECT}/workbench"


def _field(field_id: str, **kw) -> FieldDefinition:
    return FieldDefinition(**{"field_id": field_id, "name": field_id, "description": "d", "data_type": FieldDataType.NUMBER,
                              "extraction_instructions": "i", **kw})


def _seed(dsn: str, name: str, *, documents: bool = True) -> str:
    """A registry company, with one current chunk when `documents`; returns its id."""
    with transaction(dsn) as s:
        company = m.Company(name=name, sector="Energy")
        s.add(company)
        s.flush()
        if documents:
            key = f"{company.id}-10-K"
            s.add(DocumentSectionModel(section_id=f"sec_{key}", content_key=key, parser_version="p", chunker_version="2", ordinal=0,
                                       heading="h", heading_path=[], role="body", level=1, kind="text", char_start=0, char_end=5,
                                       page_start=1, page_end=1))
            s.flush()
            s.add(DocumentChunkModel(chunk_id=f"chk_{key}", doc_id=f"doc-{key}", company_id=str(company.id), doc_type="10-K",
                                     content_key=key, parser_version="p", chunker_version=CHUNKER_VERSION, section_id=f"sec_{key}",
                                     char_start=0, char_end=5, page=1, token_count=1, text="hello"))
        return str(company.id)


def _schema(*fields: FieldDefinition) -> SchemaRef:
    """The project's own schema, version 1: released, every field passed its first audit."""
    registry = SchemaRegistry()
    saved = registry.save(DataPointSchema(schema_id=SCHEMA, name="ESG: sch", fields=list(fields)))
    registry.release(SCHEMA, saved.version, released_by="u-1")
    for f in registry.get(SCHEMA, saved.version).fields:
        registry.record_first_audit(f.field_id, f.version, "u-0")
    return SchemaRef(schema_id=SCHEMA, version=saved.version)


class Env:
    def __init__(self, client: TestClient, run_store: RunStore, dsn: str) -> None:
        self.client, self.store, self.dsn = client, run_store, dsn
        self.registry = SchemaRegistry(dsn)

    def project(self, *company_names: str, fields=None, documents: bool = True) -> list[str]:
        """The project with its own schema (default: `f1` between 0 and 100 and `f2`) and these companies as its universe."""
        ids = [_seed(self.dsn, n, documents=documents) for n in company_names]
        ref = _schema(*(fields or [_field("f1", check_config=CheckConfig(min_value=0, max_value=100)), _field("f2")]))
        store.update_project(PROJECT, "u-1", patch=ProjectPatch(universe=ids), schema_ref=ref)
        return ids

    def start(self, companies: list[str], **variant) -> dict:
        r = self.client.post(URL, json={"companies": companies, "variant": variant})
        assert r.status_code == 202, r.text
        return r.json()

    def runs(self, wid: str) -> dict[str, str]:
        return {m.params["variant"]: m.run_id for m in self.store.list_runs("extraction") if m.params.get("workbench_id") == wid}

    def finish(self, run_id: str, rows: dict[str, list[dict]], error: str | None = None) -> None:
        """The run's rows per registry company id, then the run ends."""
        keys = {str(c.entity_id): c.company_id for c in self.store.load_companies(run_id)}
        for company_id, fields in rows.items():
            self.store.append_result(run_id, {"company_id": keys[company_id], "name": keys[company_id], "fields": fields})
        JobManager(self.store).finish_run(run_id, error=error)

    def get(self, wid: str) -> dict:
        return self.client.get(f"{URL}/{wid}").json()


def _row(field_id: str, value, *, checks=(), period="2024-12-31", route="review", reasons=("unreleased_version",), **kw) -> dict:
    """A trial run's stored row: everything goes to review in a trial."""
    return {"field_id": field_id, "field_name": field_id, "value": value, "confidence": 0.99, "grounded": True, "value_state": "found",
            "period_end": period, "checks": list(checks), "route": route, "route_reasons": list(reasons), **kw}


def _fail(check_id: str = "range.max") -> dict:
    return {"check_id": check_id, "layer": 1, "outcome": "fail", "severity": "warn"}


@pytest.fixture
def env(pg, tmp_path):
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "documents")
    run_store = RunStore(pg, settings.runs_dir)
    app = FastAPI()
    app.include_router(argus_project_workbench.router)
    for router in (extraction.router, argus.router, argus_projects.router, review.router):
        app.include_router(router)
    app.dependency_overrides[deps.settings_dep] = lambda: settings
    app.dependency_overrides[deps.get_run_store] = lambda: run_store
    for dep in (deps.get_registry, deps.get_xbrl_source):
        app.dependency_overrides[dep] = lambda: None
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u-1", name="Alice", role=ROLE["role"])
    ROLE["role"] = "analyst"
    return Env(TestClient(app), run_store, pg)


def test_a_dry_run_needs_3_to_5_companies_of_the_universe_with_documents(env):  # AC-62
    ids = env.project("c1", "c2", "c3")
    outsider = _seed(env.dsn, "outsider")
    bare = _seed(env.dsn, "bare", documents=False)
    store.update_project(PROJECT, "u-1", patch=ProjectPatch(universe=[*ids, bare]))
    post = lambda companies: env.client.post(URL, json={"companies": companies, "variant": {}})  # noqa: E731
    assert post(ids[:2]).status_code == 422
    assert post([*ids, *ids, *ids]).status_code == 422
    assert post([*ids[:2], outsider]).status_code == 422
    r = post([*ids[:2], bare])
    assert (r.status_code, r.json()["detail"]) == (422, "bare has no indexed documents.")
    assert post([ids[0]] * 3).status_code == 422  # three times one company is one company
    assert env.store.list_runs() == []


def test_a_dry_run_needs_the_projects_schema(env):  # AC-62
    ids = [_seed(env.dsn, n) for n in ("c1", "c2", "c3")]
    store.update_project(PROJECT, "u-1", patch=ProjectPatch(universe=ids))
    r = env.client.post(URL, json={"companies": ids, "variant": {}})
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")


def test_the_two_runs_are_trials_of_the_stored_and_the_changed_settings(env):  # AC-63
    ids = env.project("c1", "c2", "c3", "c4")
    store.update_project(PROJECT, "u-1", patch=ProjectPatch(settings={"cost_limit_usd": 10}))
    body = env.start(ids[:3], settings={"mode": "max"})
    assert body["status"] == "running"
    runs = env.runs(body["workbench_id"])
    assert sorted(runs) == ["A", "B"]
    a, b = (env.store.load_manifest(runs[v]).params for v in "AB")
    assert (a["trial"], b["trial"]) == (True, True)
    assert (a["project_id"], a["workbench_id"], a["variant"]) == (PROJECT, body["workbench_id"], "A")
    assert (b["project_id"], b["variant"]) == (PROJECT, "B")
    assert a["cost_limit_usd"] == b["cost_limit_usd"] == 10  # B keeps the stored keys it does not change
    assert a["settings"]["mode"] == "normal" and b["settings"]["mode"] == "max"
    assert a["schema_version"] == b["schema_version"] == f"{SCHEMA}:v1"
    assert [str(c.entity_id) for c in env.store.load_companies(runs["A"])] == ids[:3]


def test_changed_rules_run_as_a_draft_version_the_project_does_not_use(env):  # AC-64
    ids = env.project("c1", "c2", "c3")
    body = env.start(ids, rules={"fields": {"f1": {"check_config": {"max_value": 80}}}})
    runs = env.runs(body["workbench_id"])
    assert [env.store.load_manifest(runs[v]).params["schema_version"] for v in "AB"] == [f"{SCHEMA}:v1", f"{SCHEMA}:v2"]
    draft = env.registry.get(SCHEMA, 2)
    assert draft.release_flag is False
    f1 = draft.fields[0]
    assert (f1.version, f1.status, f1.check_config.max_value, f1.check_config.min_value) == (2, FieldStatus.DRAFT, 80, 0)
    assert store.get_project(PROJECT).schema_ref.version == 1
    assert env.registry.quality("f1", 2).first_audit_passed  # the audit the field passed as v1 is carried over


def test_a_dry_run_that_has_not_finished_has_no_rows(env):  # AC-65
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids)["workbench_id"]
    env.finish(env.runs(wid)["A"], {i: [_row("f1", 5)] for i in ids})
    got = env.get(wid)
    assert (got["status"], got["rows"]) == ("running", [])


def test_rows_show_what_each_variant_would_do_in_a_released_run(env):  # AC-66
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids, rules={"fields": {"f1": {"check_config": {"max_value": 80}}}})["workbench_id"]
    runs = env.runs(wid)
    # c1 extracts 90 for f1: inside A's maximum (100), over B's (80); c2 and c3 pass both; f2 is 7 everywhere
    env.finish(runs["A"], {i: [_row("f1", 90 if i == ids[0] else 50), _row("f2", 7)] for i in ids})
    env.finish(runs["B"], {i: [_row("f1", 90 if i == ids[0] else 50, checks=[_fail()] if i == ids[0] else []), _row("f2", 7)]
                           for i in ids})
    got = env.get(wid)
    assert got["status"] == "done"
    assert {k: sorted(v) for k, v in got["variants"].items()} == {"A": ["cost_usd", "counts", "run_id"], "B": ["cost_usd", "counts", "run_id"]}
    assert got["variants"]["A"]["counts"] == {"values": 6, "review": 0, "failed": 0}
    assert got["variants"]["B"]["counts"] == {"values": 6, "review": 1, "failed": 0}
    rows = {(r["company_id"], r["field_id"]): r for r in got["rows"]}
    assert [(r["company_id"], r["field_id"]) for r in got["rows"]] == [(i, f) for i in ids for f in ("f1", "f2")]
    first = rows[(ids[0], "f1")]
    assert first["a"] == {"value": 90, "route": "auto_accept", "failed_checks": []}  # a trial's review is not what a release does
    assert first["b"] == {"value": 90, "route": "review", "failed_checks": ["range.max"]}
    assert first["differs"] is True
    assert rows[(ids[1], "f1")]["differs"] is False and rows[(ids[1], "f1")]["b"]["route"] == "auto_accept"
    assert first["reference"] is None and first["company"] == "c1" and first["field"] == "f1"


def test_a_row_is_the_latest_period_and_a_missing_company_shows_nothing(env):  # AC-66
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids)["workbench_id"]
    runs = env.runs(wid)
    rows = {ids[0]: [_row("f1", 1, period="2023-12-31"), _row("f1", 2, period="2024-12-31")], ids[1]: [_row("f1", 3)]}
    for v in "AB":
        env.finish(runs[v], rows, error=None)
    got = {(r["company_id"], r["field_id"]): r for r in env.get(wid)["rows"]}
    assert got[(ids[0], "f1")]["a"]["value"] == 2
    assert got[(ids[2], "f1")]["a"] == {"value": None, "route": None, "failed_checks": []}


def test_a_derived_field_is_routed_from_its_routed_inputs_and_a_skipped_field_is_auto_accepted(env):  # AC-83
    fields = [_field("yes", data_type=FieldDataType.BOOLEAN), _field("skip"),
              _field("both", data_type=FieldDataType.BOOLEAN, derived_rule=DerivedRule(all_of=["yes"]))]
    ids = env.project("c1", "c2", "c3", fields=fields)
    wid = env.start(ids)["workbench_id"]
    runs = env.runs(wid)
    rows = [_row("yes", True), _row("skip", None, value_state="not_found", route_reasons=["unreleased_version", "not_applicable_by_rule"]),
            _row("both", None, value_state="not_found", route_reasons=["unreleased_version"])]  # held back: its input was in review
    for v in "AB":
        env.finish(runs[v], {i: rows for i in ids})
    got = {(r["company_id"], r["field_id"]): r for r in env.get(wid)["rows"]}
    assert got[(ids[0], "skip")]["a"]["route"] == "auto_accept"
    both = got[(ids[0], "both")]["a"]
    assert (both["value"], both["route"]) == (True, "auto_accept")


def test_a_review_sample_of_all_values_sends_every_auto_accepted_value_to_review(env):  # AC-67
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids, review={"sample_pct": 100, "always_review_fields": []})["workbench_id"]
    runs = env.runs(wid)
    for v in "AB":
        env.finish(runs[v], {i: [_row("f1", 5), _row("f2", 7)] for i in ids})
    rows = env.get(wid)["rows"]
    assert len(rows) == 6
    assert all((r["a"]["route"], r["b"]["route"], r["differs"]) == ("auto_accept", "review", True) for r in rows)


def test_always_reviewed_fields_must_be_fields_of_the_schema(env):
    ids = env.project("c1", "c2", "c3")
    r = env.client.post(URL, json={"companies": ids, "variant": {"review": {"sample_pct": 0, "always_review_fields": ["nope"]}}})
    assert r.status_code == 422 and env.store.list_runs() == []


def test_a_reference_case_shows_which_variant_matches_it(env):  # AC-68
    ids = env.project("c1", "c2", "c3")
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=env.store.runs_dir)
    add_case(settings, SCHEMA, company_id=ids[0], field_id="f1", value=90, period_end=None, note=None)
    wid = env.start(ids, rules={"fields": {"f1": {"auto_accept_min": 0.5}}})["workbench_id"]
    runs = env.runs(wid)
    env.finish(runs["A"], {i: [_row("f1", 90)] for i in ids})
    env.finish(runs["B"], {i: [_row("f1", 91)] for i in ids})
    rows = {(r["company_id"], r["field_id"]): r for r in env.get(wid)["rows"]}
    assert rows[(ids[0], "f1")]["reference"] == {"value": 90, "a_matches": True, "b_matches": False}
    assert rows[(ids[1], "f1")]["reference"] is None


def test_a_cancelled_run_fails_the_dry_run_and_it_cannot_be_adopted(env):  # AC-69
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids)["workbench_id"]
    runs = env.runs(wid)
    env.finish(runs["A"], {i: [_row("f1", 5)] for i in ids})
    JobManager(env.store).finish_run(runs["B"], error="cancelled")
    got = env.get(wid)
    assert (got["status"], got["rows"]) == ("failed", [])
    assert env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"}).status_code == 409


def test_a_run_whose_companies_all_errored_fails_the_dry_run(env):
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids)["workbench_id"]
    runs = env.runs(wid)
    env.finish(runs["A"], {i: [_row("f1", 5)] for i in ids})
    env.store.append_error(runs["B"], {"company_id": "x", "error": "boom"})
    JobManager(env.store).finish_run(runs["B"])
    assert env.get(wid)["status"] == "failed"


def _finished(env, **variant) -> tuple[str, list[str]]:
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids, **variant)["workbench_id"]
    runs = env.runs(wid)
    for v in "AB":
        env.finish(runs[v], {i: [_row("f1", 5)] for i in ids})
    return wid, ids


def test_adopting_b_makes_its_settings_review_rules_and_released_rules_the_projects(env):  # AC-70
    wid, _ = _finished(env, settings={"mode": "max"}, review={"sample_pct": 10, "always_review_fields": ["f2"]},
                       rules={"fields": {"f1": {"check_config": {"max_value": 80}}}})
    before = store.get_project(PROJECT)
    r = env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["settings"]["mode"], got["review"], got["schema_ref"], got["rev"]) == (
        "max", {"sample_pct": 10, "always_review_fields": ["f2"]}, {"schema_id": SCHEMA, "version": 2}, before.rev + 1)
    assert store.get_project(PROJECT).schema_ref.version == 2
    released = env.registry.get(SCHEMA, 2)
    assert released.release_flag and released.fields[0].status == FieldStatus.RELEASED


def test_a_dry_run_stored_before_run_review_was_removed_can_still_be_adopted(env):
    """Review of #861: a stored candidate still carries `settings.run_review`; adopting it must not trip the project settings model."""
    from arp.db.json_document_repo import JsonDocumentRepo
    from arp.domains.argus.projects.workbench import NAMESPACE

    wid, _ = _finished(env, settings={"mode": "max"})
    repo = JsonDocumentRepo(env.dsn, NAMESPACE)
    repo.update(wid, lambda doc: {**doc, "candidate": {**doc["candidate"], "settings": {**doc["candidate"]["settings"], "run_review": None}}})
    assert "run_review" in repo.get(wid)["candidate"]["settings"]
    r = env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"})
    assert (r.status_code, r.json()["settings"]["mode"]) == (200, "max")


def test_a_dry_run_that_has_not_finished_cannot_be_adopted(env):  # AC-71
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids, settings={"mode": "max"})["workbench_id"]
    assert env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"}).status_code == 409
    assert store.get_project(PROJECT).settings.mode is None


def test_only_variant_b_can_be_adopted(env):  # AC-72
    wid, _ = _finished(env, settings={"mode": "max"})
    assert env.client.post(f"{URL}/{wid}/adopt", json={"variant": "A"}).status_code == 422


def test_adopting_twice_changes_nothing_the_second_time(env):  # AC-73
    wid, _ = _finished(env, settings={"mode": "max"})
    first = env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"}).json()
    second = env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"})
    assert (second.status_code, second.json()["rev"]) == (200, first["rev"])


def test_adopt_is_refused_when_the_project_changed_since_the_dry_run(env):  # AC-74
    wid, _ = _finished(env, settings={"mode": "max"})
    store.update_project(PROJECT, "u-2", patch=ProjectPatch(settings={"cost_limit_usd": 3}))
    before = store.get_project(PROJECT)
    r = env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"})
    assert (r.status_code, r.json()["detail"]) == (409, "The project changed since this dry run.")
    assert store.get_project(PROJECT) == before


def test_adopt_does_not_release_the_draft_when_it_is_refused(env):  # AC-74
    wid, _ = _finished(env, rules={"fields": {"f1": {"check_config": {"max_value": 80}}}})
    store.update_project(PROJECT, "u-2", review=ReviewRules(sample_pct=5))
    assert env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"}).status_code == 409
    assert env.registry.get(SCHEMA, 2).release_flag is False


def test_a_dry_run_of_another_project_is_not_found(env):
    wid, _ = _finished(env)
    assert env.client.get(f"/api/argus/projects/themes/workbench/{wid}").status_code == 404
    assert env.client.get(f"{URL}/wb_nope").status_code == 404


def test_only_an_analyst_starts_or_adopts(env):  # AC-7
    ids = env.project("c1", "c2", "c3")
    ROLE["role"] = "viewer"
    assert env.client.post(URL, json={"companies": ids, "variant": {}}).status_code == 403
    assert env.client.post(f"{URL}/wb_x/adopt", json={"variant": "B"}).status_code == 403
    assert env.client.get(f"{URL}/wb_nope").status_code == 404  # reading needs a signed-in user only
    assert env.store.list_runs() == []


def test_a_second_run_that_does_not_start_cancels_the_first(env, monkeypatch):
    ids = env.project("c1", "c2", "c3")
    calls = []
    real = extraction.start_extraction

    async def flaky(req, **kw):
        calls.append(req)
        if len(calls) == 2:
            raise RuntimeError("no queue")
        return await real(req, **kw)

    monkeypatch.setattr(argus_project_workbench, "start_extraction", flaky)
    with pytest.raises(RuntimeError):
        env.client.post(URL, json={"companies": ids, "variant": {}})
    assert [m.cancel_requested for m in env.store.list_runs("extraction")] == [True]


def test_a_dry_run_is_listed_but_not_counted_as_the_projects_work(env):  # AC-75
    ids = env.project("c1", "c2", "c3")
    wid = env.start(ids)["workbench_id"]
    runs = env.runs(wid)
    for run_id in runs.values():
        env.store.append_review_item(run_id, {"item_key": f"k-{run_id}", "company_id": "x", "field": {"field_id": "f1"}})
    listed = env.client.get("/api/argus/runs", params={"project": PROJECT}).json()["runs"]
    assert sorted(r["run_id"] for r in listed) == sorted(runs.values())
    assert {r["workbench_id"] for r in listed} == {wid}
    summary = next(p for p in env.client.get("/api/argus/projects").json()["projects"] if p["project_id"] == PROJECT)
    assert (summary["runs"], summary["open_review"]) == (0, 0)
    assert env.client.get("/api/review/items", params={"project": PROJECT}).json()["items"] == []


def test_an_abandoned_draft_does_not_block_a_later_one(env):  # decision 7
    ids = env.project("c1", "c2", "c3")
    env.start(ids, rules={"fields": {"f1": {"check_config": {"max_value": 70}}}})  # never adopted
    wid = env.start(ids, rules={"fields": {"f1": {"check_config": {"max_value": 80}}}})["workbench_id"]
    runs = env.runs(wid)
    assert env.store.load_manifest(runs["B"]).params["schema_version"] == f"{SCHEMA}:v3"
    for v in "AB":
        env.finish(runs[v], {i: [_row("f1", 5)] for i in ids})
    got = env.client.post(f"{URL}/{wid}/adopt", json={"variant": "B"}).json()
    assert got["schema_ref"]["version"] == 3
    released = env.registry.get(SCHEMA, 3)
    assert released.release_flag and released.fields[0].check_config.max_value == 80
    assert env.registry.get(SCHEMA, 2).fields[0].check_config.max_value == 70  # the abandoned draft keeps its content
