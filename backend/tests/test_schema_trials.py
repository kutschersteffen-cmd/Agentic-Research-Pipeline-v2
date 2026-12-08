"""schema-workbench slice 4, over HTTP: the proposed trial sample, starting a trial and its check report
(AC-72 to AC-80, AC-86, AC-109, AC-120, AC-125, AC-129, AC-132), and slice 5: reference cases, the schema's run list and
the reference part of the report (AC-89 to AC-93, AC-96, AC-111, AC-112, AC-115, AC-134)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from arp.api import deps, run_scheduling
from arp.api.auth import Principal, current_user
from arp.api.routers import extraction, schema_cases, schema_trials
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.extraction.schema_trials import _filed_under
from arp.job_runtime.job_manager import JobManager
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, DocumentRouting, FieldDataType, FieldDefinition
from arp.storage.run_store import RunStore

ROLE = {"role": "analyst"}


def _field(field_id="f1", **kw) -> FieldDefinition:
    return FieldDefinition(**{"field_id": field_id, "name": field_id, "description": "d", "data_type": FieldDataType.NUMBER,
                              "extraction_instructions": "i", **kw})


def _seed(dsn: str, name: str, sector: str | None, *doc_types: str) -> str:
    """A registry company with one current chunk per doc type; returns its id."""
    with transaction(dsn) as s:
        company = m.Company(name=name, sector=sector)
        s.add(company)
        s.flush()
        for doc_type in doc_types:
            key = f"{company.id}-{doc_type}"
            s.add(DocumentSectionModel(section_id=f"sec_{key}", content_key=key, parser_version="p", ordinal=0, heading="h",
                                       heading_path=[], role="body", level=1, kind="text", char_start=0, char_end=5,
                                       page_start=1, page_end=1))
            s.flush()
            s.add(DocumentChunkModel(chunk_id=f"chk_{key}", doc_id=f"doc-{key}", company_id=str(company.id), doc_type=doc_type,
                                     content_key=key, parser_version="p", chunker_version=CHUNKER_VERSION, section_id=f"sec_{key}",
                                     char_start=0, char_end=5, page=1, token_count=1, text="hello"))
        return str(company.id)


@pytest.fixture
def api(pg, tmp_path, monkeypatch):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", documents_dir=tmp_path / "documents")
    store = RunStore(pg, settings.runs_dir)

    class _Launcher:
        def launch(self, run_id, job):
            pass

    async def _execute(*_a, **_k):
        return None

    monkeypatch.setattr(run_scheduling, "get_job_launcher", _Launcher)
    monkeypatch.setattr(run_scheduling, "get_llm_client", lambda: "llm")
    monkeypatch.setattr(run_scheduling, "get_verifier_llm_client", lambda: "verifier")
    monkeypatch.setattr(extraction, "execute_extraction_run", _execute)
    app = FastAPI()
    app.add_exception_handler(ClientInputError, lambda _r, e: JSONResponse({"detail": str(e)}, status_code=400))  # as main.py
    app.include_router(schema_trials.router)
    app.include_router(schema_cases.router)
    app.include_router(extraction.router)
    app.dependency_overrides[deps.settings_dep] = lambda: settings
    app.dependency_overrides[deps.get_run_store] = lambda: store
    for dep in (deps.get_registry, deps.get_xbrl_source):
        app.dependency_overrides[dep] = lambda: None
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u-1", name="Alice", role=ROLE["role"])
    ROLE["role"] = "analyst"
    return TestClient(app), store, SchemaRegistry(pg), pg


def _ids(r):
    return [c["name"] for c in r.json()["companies"]]


def test_sample_mixes_sectors_better_documented_first(api):  # AC-72, AC-74
    c, _, registry, dsn = api
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field()]))
    _seed(dsn, "e1", "Energy", "10-K", "annual_report")
    for name in ("e2", "e3"):
        _seed(dsn, name, "Energy", "10-K")
    _seed(dsn, "m1", "Materials", "10-K")
    for i in range(1, 7):
        _seed(dsn, f"u{i}", "Utilities", "10-K")
    _seed(dsn, "x1", None, "10-K")
    base = "/api/extraction/schemas/sch_a/versions/1"
    assert _ids(c.get(f"{base}/trial-sample")) == ["e1", "m1", "x1", "u1", "e2", "u2", "e3", "u3", "u4", "u5"]
    first = c.get(f"{base}/trial-sample").json()["companies"][0]
    assert first["doc_types"] == ["10-K", "annual_report"] and first["sector"] == "Energy"
    assert _ids(c.get(f"{base}/trial-sample", params={"q": "U"})) == ["u1", "u2", "u3", "u4", "u5", "u6"]


def test_sample_only_takes_the_doc_types_the_fields_look_at(api):  # AC-73, AC-120, AC-129
    c, _, registry, dsn = api
    routed = _field(document_routing=DocumentRouting(doc_types=["10-K"]))
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[routed, _field("f2", source_doc_types=["10-K"])]))
    registry.save(DataPointSchema(schema_id="sch_b", name="Beta", fields=[_field(source_doc_types=["10-K"]), _field("f2")]))
    _seed(dsn, "e1", "Energy", "10-K", "annual_report")
    _seed(dsn, "u1", "Utilities", "annual_report")
    sample = c.get("/api/extraction/schemas/sch_a/versions/1/trial-sample").json()["companies"]
    assert [(x["name"], x["doc_types"]) for x in sample] == [("e1", ["10-K"])]
    assert _ids(c.get("/api/extraction/schemas/sch_b/versions/1/trial-sample")) == ["e1", "u1"]  # one field has no list: every type


def test_sample_of_an_unknown_version_is_404(api):  # AC-75
    r = api[0].get("/api/extraction/schemas/sch_a/versions/9/trial-sample")
    assert (r.status_code, r.json()["detail"]) == (404, "Schema version not found.")


def _two_versions(registry):
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field(), _field("f2")]))
    registry.release("sch_a", 1, released_by="approver")
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field(extraction_instructions="new", version=2), _field("f2")]))


def test_trial_runs_the_version_and_its_baseline(api):  # AC-76, AC-77
    c, store, registry, dsn = api
    _two_versions(registry)
    e1, u1 = _seed(dsn, "e1", "Energy", "10-K"), _seed(dsn, "u1", "Utilities", "10-K")
    body = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [e1, u1]}).json()
    assert (body["version"], body["baseline_version"], body["companies"]) == (2, 1, [e1, u1])
    runs = {k: store.load_manifest(body[k]) for k in ("run_id", "baseline_run_id")}
    assert [(r.params["schema_version"], r.params["trial"]) for r in runs.values()] == [("sch_a:v2", True), ("sch_a:v1", True)]
    assert all([str(x.entity_id) for x in store.load_companies(r.run_id)] == [e1, u1] for r in runs.values())
    for run_id in (body["run_id"], body["baseline_run_id"]):  # the run's own companies page lists them, as for any started run
        listed = api[0].get(f"/api/extraction/runs/{run_id}/companies").json()["companies"]
        assert [c["entity_id"] for c in listed] == [e1, u1]
    only = c.post("/api/extraction/schemas/sch_a/versions/1/trials", json={"companies": [e1]}).json()
    assert (only["baseline_version"], only["baseline_run_id"]) == (None, None)


def test_trial_refuses_unknown_companies_and_bad_bodies(api):  # AC-78, AC-79, AC-132, AC-125
    c, store, registry, dsn = api
    _two_versions(registry)
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    url = "/api/extraction/schemas/sch_a/versions/2/trials"
    r = c.post(url, json={"companies": [e1, "nope"]})
    assert (r.status_code, r.json()["detail"]) == (400, "Unknown company: nope.")
    zero = "00000000-0000-0000-0000-000000000000"
    assert c.post(url, json={"companies": [zero]}).json()["detail"] == f"Unknown company: {zero}."
    assert store.list_runs() == []
    assert c.post(url, json={"companies": []}).status_code == 422
    assert c.post(url, json={"companies": [e1] * 26}).status_code == 422
    ROLE["role"] = "viewer"
    assert c.post(url, json={"companies": [e1]}).status_code == 403
    assert store.list_runs() == []


def test_a_company_with_no_chunks_is_unknown(api):
    c, _, registry, dsn = api
    _two_versions(registry)
    with transaction(dsn) as s:
        bare = m.Company(name="bare")
        s.add(bare)
        s.flush()
        bare_id = str(bare.id)
    r = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [bare_id]})
    assert r.status_code == 400


def _result(company_id: str, field_id: str, state="found"):
    return {"company_id": company_id, "name": company_id, "fields": [
        {"field_id": field_id, "value_state": state, "citations": [{"grounded": True, "page": 3}], "route": None}]}


def test_check_report_waits_for_both_runs_then_counts(api):  # AC-80, AC-86, AC-109
    c, store, registry, dsn = api
    url = "/api/extraction/schemas/sch_a/versions/2/check-report"
    _two_versions(registry)
    assert (c.get(url).status_code, c.get(url).json()["detail"]) == (404, "No trial run for this version yet.")
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    body = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [e1]}).json()
    assert c.get(url).json()["state"] == "running" and "fields" not in c.get(url).json()
    for run_id in (body["run_id"], body["baseline_run_id"]):
        store.append_result(run_id, _result(e1, "f1"))
        JobManager(store).finish_run(run_id)
    report = c.get(url).json()
    assert report["state"] == "done" and report["trial_id"] == body["trial_id"]
    assert [f["field_id"] for f in report["fields"]] == ["f1", "f2"]
    assert report["fields"][0]["baseline"]["found"] == 1
    assert report["totals"] == {"found": 1, "cited": 1, "rule_broken": 0, "uncertain": 0}


def test_check_report_of_a_failed_run_has_no_fields(api):  # AC-87
    c, store, registry, dsn = api
    _two_versions(registry)
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    body = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [e1]}).json()
    JobManager(store).finish_run(body["baseline_run_id"], error="boom")
    report = c.get("/api/extraction/schemas/sch_a/versions/2/check-report").json()
    assert report["state"] == "failed" and "fields" not in report


BASE = "/api/extraction/schemas/sch_a"  # slice 5 below: reference cases, the schema's run list, the reference part of the report


def _decision(item_key: str, decision: str, step: str, value=None, user="u-1") -> dict:
    return {"item_key": item_key, "decision": decision, "reason_code": "confirmed", "reviewer": user, "user_id": user, "role": "analyst",
            "corrected_value": {"value": value} if value is not None else None, "snapshot_id": "s", "step": step,
            "second_required": step == "first", "decided_at": f"2026-12-08T10:00:0{1 if step == 'first' else 2}Z"}


def _run(store: RunStore, e1: str, *, trial=False, version=1, schema="sch_a", decisions=(), value=12):
    """An extraction run of `e1` with one `f` row of `value`, and the given review decision rows."""
    manifest = JobManager(store).create_run("extraction", {"schema_version": f"{schema}:v{version}", "trial": trial}, 1,
                                           companies=[CompanyRef(company_id="E1", entity_id=e1, name="e1")])
    store.append_result(manifest.run_id, {"company_id": "E1", "name": "e1", "fields": [
        {"field_id": "f", "value": value, "value_state": "found", "citations": [], "period_end": None}]})
    for d in decisions:
        store.append_decision_row(manifest.run_id, {**d, "item_key": "E1:f"})
    return manifest.run_id


def _both(decision: str, value=None):
    return [_decision("", decision, "first", value), _decision("", decision, "second", value, user="u-2")]


def test_two_agreeing_reviewers_make_a_case(api):  # AC-89, AC-111
    c, store, registry, dsn = api
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field("f")]))
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    run = _run(store, e1, decisions=_both("correct", "41"))  # the review screen sends text; the field is a number
    (store.run_dir(run) / "schema.json").write_text(registry.get("sch_a").model_dump_json())
    assert c.get(f"{BASE}/reference-cases").json() == [
        {"company_id": e1, "field_id": "f", "period_end": None, "value": 41, "source": "second_review", "run_id": run,
         "schema_version": 1, "note": None}]
    store.append_result(run, {"company_id": "E1", "fields": []})  # a record without fields adds nothing
    approved = _run(store, e1, decisions=_both("approve"))
    assert [(x["run_id"], x["value"]) for x in c.get(f"{BASE}/reference-cases").json()] == [(run, 41), (approved, 12)]


def test_trial_runs_unfinished_reviews_and_rejections_are_no_cases(api):  # AC-90, AC-91, AC-112
    c, store, registry, dsn = api
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field("f")]))
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    _run(store, e1, trial=True, decisions=_both("correct", 41))
    _run(store, e1, decisions=_both("correct", 41)[:1])
    _run(store, e1, decisions=_both("reject"))
    _run(store, e1, schema="sch_ab", decisions=_both("correct", 41))
    assert c.get(f"{BASE}/reference-cases").json() == []


def test_analysts_add_cases_for_fields_of_the_schema(api):  # AC-92, AC-93, AC-134
    c, store, registry, dsn = api
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field("f")]))
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    _run(store, e1, decisions=_both("correct", 41))
    bad = c.post(f"{BASE}/reference-cases", json={"company_id": e1, "field_id": "zz", "value": 1})
    assert (bad.status_code, bad.json()["detail"]) == (400, "Field zz is not in schema sch_a.")
    assert c.post("/api/extraction/schemas/nope/reference-cases", json={"company_id": e1, "field_id": "f", "value": 1}).status_code == 404
    ROLE["role"] = "viewer"
    assert c.post(f"{BASE}/reference-cases", json={"company_id": e1, "field_id": "f", "value": 1}).status_code == 403
    ROLE["role"] = "analyst"
    assert c.post(f"{BASE}/reference-cases", json={"company_id": "u1", "field_id": "f", "value": 7}).status_code == 200
    assert [(x["source"], x["company_id"], x["value"]) for x in c.get(f"{BASE}/reference-cases").json()] == [("second_review", e1, 41), ("analyst", "u1", 7)]


def test_runs_of_a_schema_newest_first_without_a_prefix_clash(api):  # AC-96
    c, store, registry, dsn = api
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    older = _run(store, e1, trial=True, version=1)
    newer = _run(store, e1, version=2)
    _run(store, e1, schema="sch_ab")
    runs = c.get(f"{BASE}/runs").json()
    assert [(r["run_id"], r["version"], r["trial"]) for r in runs] == [(newer, 2, False), (older, 1, True)]
    assert set(runs[0]) == {"run_id", "version", "trial", "status", "created_at"}


def test_check_report_compares_the_reference_cases(api):  # AC-115
    c, store, registry, dsn = api
    _two_versions(registry)
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    c.post(f"{BASE}/reference-cases", json={"company_id": e1, "field_id": "f1", "value": 12})
    c.post(f"{BASE}/reference-cases", json={"company_id": "elsewhere", "field_id": "f1", "value": 1})
    body = c.post(f"{BASE}/versions/2/trials", json={"companies": [e1]}).json()
    for run_id, value in ((body["run_id"], 12), (body["baseline_run_id"], 11)):
        store.append_result(run_id, {**_result("E1", "f1"), "fields": [{**_result("E1", "f1")["fields"][0], "value": value}]})
        JobManager(store).finish_run(run_id)
    # the trial's companies carry the registry id, the rows the run's own key
    for run_id in (body["run_id"], body["baseline_run_id"]):
        store.save_companies(run_id, [CompanyRef(company_id="E1", entity_id=e1, name="e1")])
    ref = c.get(f"{BASE}/versions/2/check-report").json()["reference"]
    assert (ref["cases"], ref["matched_version"], ref["matched_baseline"]) == (1, 1, 0)
    assert [(d["version_value"], d["baseline_value"]) for d in ref["differences"]] == [(12, 11)]


def test_check_report_of_a_run_where_every_company_errored_is_failed(api):
    c, store, registry, dsn = api
    _two_versions(registry)
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    body = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [e1]}).json()
    for errored in ("run_id", "baseline_run_id"):  # either run having no result at all fails the trial
        for run_id in (body["run_id"], body["baseline_run_id"]):
            if run_id == body[errored]:
                store.append_error(run_id, {"company_id": e1, "error": "no documents"})
            else:
                store.append_result(run_id, _result(e1, "f1"))
            JobManager(store).finish_run(run_id)
        report = c.get("/api/extraction/schemas/sch_a/versions/2/check-report").json()
        assert report["state"] == "failed" and "fields" not in report
        body = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [e1]}).json()


def test_trial_stands_without_a_baseline_that_did_not_start(api, monkeypatch):
    c, store, registry, dsn = api
    _two_versions(registry)
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    real, calls = schema_trials.start_extraction, []

    async def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("no launcher")
        return await real(*a, **k)

    monkeypatch.setattr(schema_trials, "start_extraction", flaky)
    body = c.post("/api/extraction/schemas/sch_a/versions/2/trials", json={"companies": [e1]}).json()
    assert (body["baseline_version"], body["baseline_run_id"]) == (None, None)
    assert [r.run_id for r in store.list_runs()] == [body["run_id"]]


def test_a_company_is_filed_under_the_folder_its_documents_are_in(tmp_path):
    (tmp_path / "nel").mkdir()
    (tmp_path / "BAS").mkdir()
    assert [_filed_under(k, tmp_path) for k in ("NEL", "BAS", "NUE")] == ["nel", "BAS", "NUE"]
    assert _filed_under("NEL", tmp_path / "missing") == "NEL"


def test_reference_cases_are_only_worked_out_for_a_finished_trial(api, monkeypatch):
    c, store, registry, dsn = api
    _two_versions(registry)
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    body = c.post(f"{BASE}/versions/2/trials", json={"companies": [e1]}).json()
    asked = []
    monkeypatch.setattr(schema_trials, "reference_cases", lambda *a: asked.append(a) or [])
    assert c.get(f"{BASE}/versions/2/check-report").json()["state"] == "running"
    assert asked == []
    for run_id in (body["run_id"], body["baseline_run_id"]):
        JobManager(store).finish_run(run_id)
    assert c.get(f"{BASE}/versions/2/check-report").json()["reference"]["cases"] == 0
    assert len(asked) == 1
