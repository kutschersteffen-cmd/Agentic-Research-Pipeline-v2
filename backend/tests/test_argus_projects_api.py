"""Argus projects, slice 1 (spec argus-projects): the API, the schema copy, flows, run and review filters, summary, results."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app
from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.db.companies import ensure_universe_company
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects.schema_copy import build_copy
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.datapoints import DataPointSchema

PROJECTS = "/api/argus/projects"


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def run_store(settings, pg):
    return RunStore(pg, settings.runs_dir)


@pytest.fixture
def client(settings, run_store):
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_run_store] = lambda: run_store
    yield TestClient(app)
    for dep in (settings_dep, get_run_store, current_user):
        app.dependency_overrides.pop(dep, None)


def _company(name: str) -> str:
    with transaction() as session:
        return str(ensure_universe_company(session, name.lower(), name=name))


def _source(settings, *, released: bool = True, schema_id: str = "sch_src") -> DataPointSchema:
    """f2 is the sum of f1 and a rule reads f1; f1 passed its first audit."""
    field = {"description": "d", "data_type": "number", "extraction_instructions": "Look"}
    body = {"schema_id": schema_id, "name": "Source", "fields": [
        {"field_id": "f1", "name": "F1", "unit": "t", **field},
        {"field_id": "f2", "name": "F2", "unit": "t", **field, "check_config": {"sum_of": ["f1"]},
         "rules": [{"kind": "requires", "rule_id": "r1", "field": "f1", "equals": True}]}]}
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = registry.save(DataPointSchema.model_validate(body))
    if not released:
        return saved
    out = registry.release(saved.schema_id, saved.version, "approver")
    registry.record_first_audit("f1", 1, "approver")
    return out


def _copy(client, source: DataPointSchema, project: str = "esg"):
    return client.post(f"{PROJECTS}/{project}/schema", json={"from": {"schema_id": source.schema_id, "version": source.version}})


def test_four_projects_listed_and_one_read(client):  # AC-1, AC-2, AC-3
    body = client.get(PROJECTS).json()["projects"]
    assert [(p["project_id"], p["name"], p["runs"], p["open_review"], p["companies"], p["covered"], p["rev"]) for p in body] == [
        ("proxy-usa", "Proxy USA", 0, 0, 0, 0, 1), ("esg", "ESG", 0, 0, 0, 0, 1), ("green-bonds", "Green Bonds", 0, 0, 0, 0, 1),
        ("themes", "Themes", 0, 0, 0, 0, 1)]
    esg = client.get(f"{PROJECTS}/esg").json()
    assert (esg["universe"], esg["document_kinds"], esg["schema_ref"], esg["source_schema_ref"], esg["rev"]) == (
        [], ["annual_report", "sustainability_report"], None, None, 1)
    assert set(esg["settings"].values()) == {None} and esg["review"] == {"sample_pct": 0, "always_review_fields": []}
    assert client.get(f"{PROJECTS}/nope").status_code == 404


def test_a_person_adds_a_project(client, settings):
    r = client.post(PROJECTS, json={"name": "  Water & Risk "})
    assert r.status_code == 201
    assert (r.json()["project_id"], r.json()["name"], r.json()["universe"], r.json()["schema_ref"], r.json()["rev"]) == ("water-risk", "Water & Risk", [], None, 1)
    assert client.get(f"{PROJECTS}/water-risk").json() == r.json()
    assert client.post(PROJECTS, json={"name": "water & risk"}).status_code == 409  # the same name again
    assert client.post(PROJECTS, json={"name": "Water / Risk"}).json()["project_id"] == "water-risk-2"  # another name, the same id
    assert client.post(PROJECTS, json={"name": "New"}).json()["project_id"] == "new-2"  # `new` is the form's address
    assert client.post(PROJECTS, json={"name": "水"}).json()["project_id"] == "project"
    assert [p["name"] for p in client.get(PROJECTS).json()["projects"]] == [
        "Proxy USA", "ESG", "Green Bonds", "Themes", "New", "Water & Risk", "Water / Risk", "水"]
    for bad in ({"name": "   "}, {"name": "x" * 61}, {}, {"name": "A", "universe": []}):
        assert client.post(PROJECTS, json=bad).status_code == 422
    source = _source(settings)
    copied = _copy(client, source, "water-risk")  # an added project works like the first four
    assert copied.status_code == 200 and copied.json()["schema_ref"]["schema_id"].startswith("water-risk__")


def test_patch_replaces_settings_whole_and_validates(client):  # AC-4..6, AC-8, AC-9
    a, b = _company("Alpha"), _company("Beta")
    r = client.patch(f"{PROJECTS}/esg", json={"universe": [a, b], "document_kinds": ["10-K", "DEF-14A"]})
    assert r.status_code == 200 and (r.json()["universe"], r.json()["rev"]) == ([a, b], 1)
    assert client.patch(f"{PROJECTS}/esg", json={"settings": {"cost_limit_usd": 10}}).json()["rev"] == 2
    r = client.patch(f"{PROJECTS}/esg", json={"settings": {"mode": "max"}}).json()
    assert (r["settings"]["mode"], r["settings"]["cost_limit_usd"]) == ("max", None)
    for bad in ({"document_kinds": ["nope"]}, {"universe": ["00000000-0000-0000-0000-000000000001"]},
                {"settings": {"cost_limit_usd": 0}}):
        assert client.patch(f"{PROJECTS}/esg", json=bad).status_code == 422
    after = client.get(f"{PROJECTS}/esg").json()
    assert (after["universe"], after["document_kinds"], after["settings"]["mode"]) == ([a, b], ["10-K", "DEF-14A"], "max")


def test_a_mistyped_settings_key_is_refused_and_keeps_the_overrides(client):  # AC-8
    client.patch(f"{PROJECTS}/esg", json={"settings": {"cost_limit_usd": 10}})
    assert client.patch(f"{PROJECTS}/esg", json={"settings": {"cost_limit": 10}}).status_code == 422
    after = client.get(f"{PROJECTS}/esg").json()
    assert (after["settings"]["cost_limit_usd"], after["rev"]) == (10, 2)


def test_the_universe_is_read_in_a_fixed_number_of_statements(client, settings):
    from sqlalchemy import event

    from arp.db.engine import get_engine

    _copy(client, _source(settings))
    counts = []
    for n in (2, 6):
        client.patch(f"{PROJECTS}/esg", json={"universe": [_company(f"Co{n}-{i}") for i in range(n)]})
        client.get(f"{PROJECTS}/esg/results")  # the flow store's one-time import runs on its first read
        seen: list[str] = []
        engine = get_engine(settings.postgres_dsn)
        listener = (lambda log: lambda conn, cursor, statement, *a: log.append(statement))(seen)
        event.listen(engine, "before_cursor_execute", listener)
        try:
            assert client.get(f"{PROJECTS}/esg/results").status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        counts.append(len(seen))
    assert counts[0] == counts[1]


def test_a_viewer_cannot_write(client, settings):  # AC-7
    source = _source(settings)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert client.patch(f"{PROJECTS}/esg", json={"name": "X"}).status_code == 403
    assert _copy(client, source).status_code == 403
    assert client.post(f"{PROJECTS}/esg/flows").status_code == 403
    assert client.get(f"{PROJECTS}/esg").json()["name"] == "ESG"


def test_the_copy_is_a_released_schema_of_the_project(client, settings):  # AC-10, AC-12, AC-13
    source = _source(settings)
    r = _copy(client, source)
    assert r.status_code == 200, r.text
    project = r.json()
    assert project["schema_ref"] == {"schema_id": "esg__sch_src", "version": 1}
    assert project["source_schema_ref"] == {"schema_id": "sch_src", "version": 1} and project["rev"] == 2
    copy = SchemaRegistry(settings.postgres_dsn).get("esg__sch_src", 1)
    assert copy.release_flag and [f.field_id for f in copy.fields] == ["esg__f1", "esg__f2"]
    quality = SchemaRegistry(settings.postgres_dsn).quality("esg__f1", 1)
    assert (quality.first_audit_passed, quality.audited_by) == (True, "copied from sch_src")
    assert not SchemaRegistry(settings.postgres_dsn).quality("esg__f2", 1).first_audit_passed  # f2 never passed
    again = _copy(client, source)
    assert (again.status_code, again.json()["detail"]) == (409, "This project already has its schema.")


def test_references_inside_the_copy_follow_the_new_ids(settings):  # AC-11
    source = _source(settings)
    copy = build_copy("green-bonds", "Green Bonds", source)
    f2 = copy.fields[1]
    assert f2.field_id == "green_bonds__f2" and f2.check_config.sum_of == ["green_bonds__f1"]
    assert f2.rules[0].field == "green_bonds__f1" and source.fields[1].check_config.sum_of == ["f1"]


def test_sources_that_cannot_be_copied_are_422(client, settings):  # AC-14, AC-80
    draft = _source(settings, released=False, schema_id="sch_draft")
    r = _copy(client, draft)
    assert (r.status_code, r.json()["detail"]) == (422, "Release this version first.")
    assert client.post(f"{PROJECTS}/esg/schema", json={"from": {"schema_id": "missing", "version": 1}}).status_code == 422
    bound = _source(settings, schema_id="transition_plan_indicators")
    r = _copy(client, bound)
    assert (r.status_code, r.json()["detail"]) == (422, "This schema cannot be copied.")
    assert client.get(f"{PROJECTS}/esg").json()["schema_ref"] is None


def test_a_flow_needs_a_schema_and_companies_then_carries_the_project(client, settings):  # AC-15, AC-16, AC-17
    a, b = _company("Alpha"), _company("Beta")
    r = client.post(f"{PROJECTS}/esg/flows")
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")
    _copy(client, _source(settings))
    r = client.post(f"{PROJECTS}/esg/flows")
    assert (r.status_code, r.json()["detail"]) == (409, "Choose companies first.")
    client.patch(f"{PROJECTS}/esg", json={"universe": [a, b], "document_kinds": ["10-K"], "settings": {"cost_limit_usd": 10}})
    r = client.post(f"{PROJECTS}/esg/flows")
    assert r.status_code == 201, r.text
    flow = r.json()
    assert (flow["project_id"], flow["project_rev"], flow["doc_types"], flow["started_from"]) == ("esg", 3, ["10-K"], "Saved universe")
    assert [c["entity_id"] for c in flow["companies"]] == [a, b]
    assert flow["schema_choice"] == {"kind": "schema", "schema_id": "esg__sch_src", "version": 1, "profile": None, "pinned": True}
    assert (flow["settings"]["profile"], flow["settings"]["overrides"]["cost_limit_usd"]) == ("Standard", 10)


def test_runs_and_review_items_filter_by_project(client, run_store):  # AC-20, AC-21, AC-22, AC-23
    for run_id, params in (("extraction_p", {"project_id": "esg", "project_rev": 1}), ("extraction_s", {}),
                           ("extraction_b1", {"project_id": "esg", "batch_id": "b"}), ("extraction_b2", {"project_id": "esg", "batch_id": "b"}),
                           ("extraction_w", {"project_id": "esg", "workbench_id": "wb1"})):
        run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", company_count=1, params=params, created_at="2026-12-01T00:00:00Z"))
        run_store.save_companies(run_id, [CompanyRef(company_id="x", name="X")])
        run_store.append_review_item(run_id, {"item_key": f"k-{run_id}", "company_id": "x", "field": {"field_id": "f"}})
    rows = client.get("/api/argus/runs", params={"project": "esg"}).json()["runs"]
    assert sorted(r.get("run_id") or r["batch_id"] for r in rows) == ["b", "extraction_p", "extraction_w"]  # the batch is one row
    assert {r["project_id"] for r in rows} == {"esg"} and [r["workbench_id"] for r in rows if r.get("run_id") == "extraction_w"] == ["wb1"]
    assert client.get("/api/argus/runs", params={"project": "themes"}).json()["runs"] == []
    assert len(client.get("/api/argus/runs").json()["runs"]) == 4
    both = client.get("/api/argus/runs").json()["runs"]
    assert next(r for r in both if r.get("run_id") == "extraction_s")["project_id"] is None
    keys = {i["item_key"] for i in client.get("/api/review/items", params={"project": "esg"}).json()["items"]}
    assert keys == {"k-extraction_p", "k-extraction_b1", "k-extraction_b2"}  # the dry run's item is not the project's
    esg = next(p for p in client.get(PROJECTS).json()["projects"] if p["project_id"] == "esg")
    assert (esg["runs"], esg["open_review"]) == (2, 3)  # the batch counts once; the dry run not at all


def _started(client, settings, tmp_path, monkeypatch, *, project: bool, addon: str | None = None, review: dict | None = None):
    """A flow with one kept file started through `POST /flows/{id}/start`; returns the params the run is created with."""
    response, seen = start_flow(client, settings, tmp_path, monkeypatch, project=project, addon=addon, review=review)
    assert response.status_code == 200
    return seen[0]


def start_flow(client, settings, tmp_path, monkeypatch, *, project: bool = False, addon: str | None = None,
               review: dict | None = None, profile: str = "Standard", overrides: dict | None = None):
    """The answer of `POST /flows/{id}/start` for a flow with one kept file, and the params of each run created."""
    from arp.api.routers import extraction
    from tests.pdf_fixtures import FILLER, make_pdf

    seen: list = []

    def create(schema, companies, settings, run_store, *, trial=False, extra_params=None, already_registered=False, run_rules=None):
        seen.append(extra_params)  # what `_create_run` writes into the manifest params
        run_store.save_manifest(RunManifest(run_id="extraction_one", run_type="extraction", company_count=1, status="running"))
        return "extraction_one"

    monkeypatch.setattr(extraction, "create_extraction_run", create)
    monkeypatch.setattr(extraction, "build_llm_client", lambda settings: None)  # no model is called
    monkeypatch.setattr(extraction, "build_verifier_llm_client", lambda settings: None)
    monkeypatch.setattr(extraction, "_enqueue_run", lambda *a, **k: None)
    schema = _source(settings)
    fid = client.post("/api/argus/flows").json()["flow_id"]
    client.post(f"/api/argus/flows/{fid}/companies/upload", files={"file": ("u.csv", "name,company_id\nApple Inc,aapl\n")})
    client.patch(f"/api/argus/flows/{fid}", json={"reporting_year": 2025, "step": 3, "schema_choice": {
        "kind": "schema", "schema_id": schema.schema_id, "version": schema.version, "pinned": True}})
    pdf = make_pdf(tmp_path / "aapl.pdf", ["Apple Inc Annual Report 2025", FILLER], n_pages=2).read_bytes()
    client.post(f"/api/argus/flows/{fid}/documents/upload", data={"company_id": "aapl", "doc_type": "10-K"},
                files={"file": ("aapl.pdf", pdf, "application/pdf")})
    client.post(f"/api/argus/flows/{fid}/files", json={"all_that_pass": True})
    store = FlowStore(settings.postgres_dsn, settings.runs_dir / "argus_flows")

    def mark(f) -> None:
        f.settings.profile, f.settings.overrides.cost_limit_usd = profile, 10
        for key, value in (overrides or {}).items():
            setattr(f.settings.overrides, key, value)
        if project:
            f.project_id, f.project_rev, f.project_review = "esg", 4, review or {"sample_pct": 5, "always_review_fields": []}
            f.project_addon = addon

    store.update(fid, mark)
    return client.post(f"/api/argus/flows/{fid}/start"), seen


def test_start_records_the_project_in_the_run_params(client, settings, tmp_path, monkeypatch):  # AC-18
    params = _started(client, settings, tmp_path, monkeypatch, project=True)
    assert (params["project_id"], params["project_rev"], params["cost_limit_usd"]) == ("esg", 4, 10)
    assert params["project_review"] == {"sample_pct": 5, "always_review_fields": []}
    assert "workbench_id" not in params and "variant" not in params and "project" not in params


def test_start_works_out_the_fields_that_are_not_ready_at_that_moment(client, settings, tmp_path, monkeypatch):  # AC-69, AC-70
    from arp.domains.argus.projects import readiness
    calls: list = []
    monkeypatch.setattr(readiness, "not_ready_fields", lambda project, run_store, addon_id=None, schema=None: calls.append((addon_id, schema.schema_id)) or ["f1"])
    review = {"sample_pct": 0, "always_review_fields": [], "require_ready": True}
    params = _started(client, settings, tmp_path, monkeypatch, project=True, addon="a1", review=review)  # the flow was made without a list
    assert params["project_review"] == {**review, "not_ready_fields": ["f1"]}
    assert calls == [("a1", "sch_src")]  # the fields of the schema the flow picked, which need not be the project's own


def test_start_leaves_a_run_without_the_switch_alone(client, settings, tmp_path, monkeypatch):  # AC-71
    from arp.domains.argus.projects import readiness
    monkeypatch.setattr(readiness, "not_ready_fields", lambda *a, **k: pytest.fail("the fields are only needed with `require_ready`"))
    assert "not_ready_fields" not in _started(client, settings, tmp_path, monkeypatch, project=True)["project_review"]


def test_a_flow_without_a_project_starts_as_before(client, settings, tmp_path, monkeypatch):  # AC-19
    params = _started(client, settings, tmp_path, monkeypatch, project=False)
    assert params["cost_limit_usd"] == 10 and not any(k.startswith("project") for k in params)


def test_results_table_has_the_projects_fields_and_one_row_per_company(client, settings, run_store):  # AC-24
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    _copy(client, _source(settings))
    client.patch(f"{PROJECTS}/esg", json={"universe": [a, b, c]})
    with transaction() as session:
        import uuid

        from arp.db.companies import universe_key
        keys = [universe_key(session, uuid.UUID(i)) for i in (a, b)]
    for n, key in enumerate(keys):
        run_id = f"extraction_r{n}"
        run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", company_count=1, created_at="2026-12-01T00:00:00Z",
                                            params={"project_id": "esg", "schema_version": "esg__sch_src:v1"}))
        run_store.save_companies(run_id, [CompanyRef(company_id=key, name=f"C{n}")])
        run_store.append_result(run_id, {"company_id": key, "name": f"C{n}", "issuer_key": f"ik{n}", "fields": [
            {"field_id": "esg__f1", "field_name": "F1", "value": 5 + n, "confidence": 0.9, "value_state": "found", "unit": "t",
             "period_end": "2025-12-31", "route": "auto_accept"}]})
    body = client.get(f"{PROJECTS}/esg/results").json()
    assert body["year"] == 2025 and [f["field_id"] for f in body["fields"]] == ["esg__f1", "esg__f2"]
    assert [r["company_id"] for r in body["rows"]] == [a, b, c]
    cell = body["rows"][0]["values"]["esg__f1"]
    assert cell == {"value": 5, "unit": "t", "status": "unreviewed", "needs_review": False, "schema_version": 1}
    assert body["rows"][2]["values"] == {}
    esg = next(p for p in client.get(PROJECTS).json()["projects"] if p["project_id"] == "esg")
    assert (esg["companies"], esg["covered"], esg["runs"]) == (3, 2, 2)
