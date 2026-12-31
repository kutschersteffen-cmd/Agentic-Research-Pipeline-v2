"""Argus projects, the backend base of spec argus-project-screens (slice 1): company sources, run plan and start, automatic
runs, the matrix over years, the schema comparison and dataset versions."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text, update

from arp.api.auth import Principal, current_user
from arp.api.deps import get_document_content_store
from arp.api.main import app
from arp.api.routers import extraction
from arp.db.companies import universe_key
from arp.db.fields import SchemaRegistry
from arp.db.models import CompanyIdentifier, Document, Run
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Source
from arp.domains.argus.projects.themes import receive_theme, take_theme
from arp.ingestion.registry import DocumentsOfKinds
from arp.schemas.common import CompanyRef, DocType, RunManifest
from arp.schemas.datapoints import DataPointSchema
from arp.storage.document_store import DocumentContentStore
from arp.worker.project_runs import project_pass
from tests.test_argus_projects_api import PROJECTS, _company, _copy, _source, client, run_store, settings  # noqa: F401 - fixtures

ESG = f"{PROJECTS}/esg"
NOW = datetime.now(UTC)


def _hold(portfolio: str, day: str, companies: list[str]) -> None:
    """A snapshot of the portfolio that holds one share of each company."""
    with transaction() as s:
        if s.get(PortfolioModel, portfolio) is None:
            s.add(PortfolioModel(portfolio_id=portfolio, name=f"Fund {portfolio}", tags=[]))
        for c in companies:
            if s.get(SecurityModel, f"sec-{c}") is None:
                s.add(SecurityModel(security_id=f"sec-{c}", name="Share", asset_class="equity", currency="EUR", company_uuid=uuid.UUID(c)))
        s.flush()
        for c in companies:
            s.add(HoldingModel(kind="portfolio", portfolio_id=portfolio, security_id=f"sec-{c}", as_of_date=day, quantity=1, currency="EUR"))


def _document(company: str, *, kind: str = "annual_report", seen: datetime = NOW, doc_id: str | None = None) -> str:
    doc_id = doc_id or f"doc_{uuid.uuid4().hex[:12]}"
    with transaction() as s:
        s.add(Document(doc_id=doc_id, company_id=uuid.UUID(company), doc_type=kind, title="Report", content_key=doc_id, first_seen_at=seen, last_seen_at=seen))
    return doc_id


def _key(company: str) -> str:
    with transaction() as s:
        return universe_key(s, uuid.UUID(company))


def _run(run_store, run_id: str, asked: list[str], done: dict[str, list[dict]], *, started: datetime = NOW, status: str = "completed",
         cost: float = 0.0, read: dict[str, list[str]] | None = None, version: int = 1) -> None:
    """A stored project run over `asked`; `done`: company -> the fields of its record; `read`: company -> document ids."""
    run_store.save_manifest(RunManifest(
        run_id=run_id, run_type="extraction", status=status, company_count=len(asked), completed_count=len(done), estimated_cost_usd=cost,
        created_at=started.isoformat(), params={"project_id": "esg", "schema_version": f"esg__sch_src:v{version}"}))
    run_store.save_companies(run_id, [CompanyRef(company_id=_key(c), entity_id=uuid.UUID(c), name=c[:4]) for c in asked])
    for c, fields in done.items():
        run_store.append_result(run_id, {"company_id": _key(c), "name": c[:4], "issuer_key": c, "fields": fields,
                                         "documents": [{"doc_id": d} for d in (read or {}).get(c, [])]})


def _field(name: str, value, *, year: int = 2025, route: str = "auto_accept", **more) -> dict:
    return {"field_id": f"esg__{name}", "field_name": name, "value": value, "value_state": "found" if value is not None else "not_found",
            "unit": "t", "period_end": f"{year}-12-31", "route": route, "confidence": 0.9, **more}


def _decide(run_store, run_id: str, company: str, field: str, *, decision: str = "approve", year: int = 2025, at: datetime = NOW, **more) -> None:
    run_store.append_decision_row(run_id, {
        "item_key": f"{company}:esg__{field}:{year}-12-31", "decision": decision, "reason_code": "confirmed", "reviewer": "Ana", "user_id": "u_ana",
        "role": "analyst", "step": "first", "snapshot_id": "s", "decided_at": at.isoformat(), **more})


def _companies(plan: dict, scope: str) -> list[str]:
    return [c["company_id"] for c in plan["scopes"][scope]["companies"]]


@pytest.fixture
def starts(monkeypatch):
    """Runs are created for real and their jobs queued; no model client is built."""
    from arp.argus import scheduled_start

    for module in (extraction, scheduled_start):
        monkeypatch.setattr(module, "build_llm_client", lambda _: None)
        monkeypatch.setattr(module, "build_verifier_llm_client", lambda _: None)


# --- companies -------------------------------------------------------------------------------------------------------


def test_a_new_project_has_the_default_setup(client):  # AC-1
    assert client.get(ESG).json()["setup"] == {
        "sources": [], "auto_run": False, "prior_years": 2, "report_due_months": 9, "evidence_months": 12, "revenue_share_fields": {},
        "bonds": [], "themes_taken": [], "reports_accepted": {}}


def test_sources_make_the_companies_and_a_preview_stores_nothing(client):  # AC-3, AC-4
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    _hold("P", "2026-12-01", [b, a])
    for company in (a, b):
        _document(company)
    sources = [{"kind": "list", "id": "portfolio:P"}, {"kind": "companies", "company_ids": [b, c]}]
    before = client.get(ESG).json()
    assert client.post(f"{ESG}/setup/preview", json={"sources": sources}).json() == {
        "companies": 3, "duplicates": 1, "without_report": 1, "sources": [{"label": "Fund P", "companies": 2}, {"label": "Own list", "companies": 2}]}
    assert client.get(ESG).json() == before
    saved = client.put(f"{ESG}/setup", json={"sources": sources}).json()
    assert (saved["universe"], saved["rev"]) == ([a, b, c], before["rev"])
    only = client.put(f"{ESG}/setup", json={"prior_years": 4}).json()  # the other keys stay
    assert (only["universe"], only["setup"]["prior_years"], len(only["setup"]["sources"])) == ([a, b, c], 4, 2)


def test_setup_refuses_what_arp_does_not_know(client):  # AC-8
    for body, detail in (
        ({"sources": [{"kind": "list", "id": "portfolio:nope"}]}, "Unknown company list: portfolio:nope."),
        ({"sources": [{"kind": "theme", "id": "tax:1"}]}, "Unknown theme: tax:1."),
        ({"revenue_share_fields": {"grid": "nope"}}, "Unknown field."), ({"bonds": ["nope"]}, "Unknown bond.")):
        answer = client.put(f"{ESG}/setup", json=body)
        assert (answer.status_code, answer.json()["detail"]) == (422, detail)
    for body in ({"themes_taken": []}, {"reports_accepted": {}}, {"prior_years": 5}, {"auto_run": None}):
        assert client.put(f"{ESG}/setup", json=body).status_code == 422
    assert client.get(ESG).json()["setup"]["sources"] == []


def test_a_viewer_changes_nothing(client):  # AC-9
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    answers = [client.put(f"{ESG}/setup", json={}), client.post(f"{ESG}/runs", json={"scope": "all"}), client.post(f"{ESG}/datasets", json={}),
               client.post(f"{ESG}/schema/take", json={"version": 1, "source_field_ids": []}), client.post(f"{ESG}/setup/preview", json={"sources": []})]
    assert [a.status_code for a in answers] == [403] * 5


def test_patching_the_companies_replaces_every_source(client):  # AC-7
    a, b = _company("Alpha"), _company("Beta")
    _hold("P", "2026-12-01", [a, b])
    client.put(f"{ESG}/setup", json={"sources": [{"kind": "list", "id": "portfolio:P"}]})
    project = client.patch(ESG, json={"universe": [a]}).json()
    [source] = project["setup"]["sources"]
    assert (source["kind"], source["company_ids"], project["universe"]) == ("companies", [a], [a])


def test_companies_stored_before_there_was_a_setup_read_as_one_list(client):
    a = _company("Alpha")
    client.patch(ESG, json={"universe": [a]})
    with transaction() as s:
        s.get(store.ProjectModel, "esg").setup = {}
    [source] = client.get(ESG).json()["setup"]["sources"]
    assert (source["kind"], source["label"], source["company_ids"]) == ("companies", "Own list", [a])


def test_a_picked_bond_brings_its_issuer_and_outlives_a_change_of_companies(client):  # decision 2
    a, b = _company("Alpha"), _company("Beta")
    with transaction() as s:
        s.add(SecurityModel(security_id="bond", name="Bond", asset_class="corporate_bond", currency="EUR", company_uuid=uuid.UUID(b)))
    assert client.put(f"{ESG}/setup", json={"bonds": ["bond"]}).json()["universe"] == [b]
    assert client.patch(ESG, json={"universe": [a]}).json()["universe"] == [a, b]


def test_a_theme_counts_elsewhere_once_the_themes_project_took_it(client):  # AC-105
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    for theme in (Source(kind="theme", id="tax:1", label="Hydrogen v1", company_ids=[a, c]), Source(kind="theme", id="tax:2", label="Hydrogen v2", company_ids=[a, b])):
        receive_theme("themes", theme, "ben")
        take_theme("themes", theme.id, "ben")  # a newer version replaces it
    project = client.put(f"{ESG}/setup", json={"sources": [{"kind": "theme", "id": "tax:2", "company_ids": [c]}]}).json()
    assert (project["universe"], project["setup"]["sources"][0]["label"]) == ([a, b], "Hydrogen v2")
    assert client.get(f"{PROJECTS}/themes").json()["setup"]["themes_taken"] == ["tax:2"]


def test_a_file_names_companies_by_id_isin_ticker_or_name(client):  # decision 3
    a, b, c = _company("Alpha"), _company("Beta"), _company("Twin")
    with transaction() as s:
        s.add(CompanyIdentifier(company_id=uuid.UUID(b), scheme="ISIN", value="DE0007037129"))
        s.add(CompanyIdentifier(company_id=uuid.UUID(c), scheme="TICKER", value="TWN"))
        from arp.db.models import Company

        s.add(Company(name="twin"))
    csv = "Name,ISIN,Ticker\nWhatever,de0007037129,\nTwin,,\nalpha,,\nGhost,,\n"
    body = client.post(f"{ESG}/setup/resolve", files={"file": ("list.csv", csv)}).json()
    assert ([f["company_id"] for f in body["found"]], body["not_found"], body["unclear"]) == ([b, a], ["Ghost"], ["Twin"])
    lines = client.post(f"{ESG}/setup/resolve", files={"file": ("list.txt", f"{a}\ntwn\n\nGhost\n")}).json()
    assert ([f["company_id"] for f in lines["found"]], lines["not_found"]) == ([a, c], ["Ghost"])
    semicolons = client.post(f"{ESG}/setup/resolve", files={"file": ("list.csv", "Name;ISIN\n\"Whatever, Inc\";DE0007037129\nGhost;\n")}).json()
    assert ([f["company_id"] for f in semicolons["found"]], semicolons["not_found"]) == ([b], ["Ghost"])
    headless = client.post(f"{ESG}/setup/resolve", files={"file": ("list.csv", "Alpha\nBeta\n")}).json()
    assert [f["name"] for f in headless["found"]] == ["Alpha", "Beta"]
    assert client.post(f"{ESG}/setup/resolve", files={"file": ("list.xlsx", b"\xff\xfe")}).status_code == 422


# --- the run plan and the start --------------------------------------------------------------------------------------


def test_the_plan_names_what_blocks_a_run(client, settings):  # AC-10, AC-14
    plan = client.get(f"{ESG}/run-plan").json()
    assert plan["blocked"] == ["Choose companies first.", "Copy a schema first."] and plan["cost_limit_usd"] > 0
    client.patch(ESG, json={"universe": [_company("Alpha")]})
    plan = client.get(f"{ESG}/run-plan").json()
    assert (plan["blocked"], plan["cost_per_company_usd"], plan["scopes"]["all"]["expected_cost_usd"]) == (["Copy a schema first."], None, None)
    assert client.post(f"{ESG}/runs", json={"scope": "all"}).json()["detail"] == "Copy a schema first."
    _copy(client, _source(settings))
    assert client.get(f"{ESG}/run-plan").json()["blocked"] == []
    answer = client.post(f"{ESG}/runs", json={"scope": "all"})
    assert (answer.status_code, answer.json()["detail"]) == (409, "No company to run.")


def test_the_plan_tells_new_all_and_failed_apart(client, run_store):  # AC-11, AC-12, AC-13
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    client.patch(ESG, json={"universe": [a, b, c]})
    _document(a, kind="10-K", seen=NOW - timedelta(days=2))  # a 10-K is an annual report
    _document(b, seen=NOW - timedelta(days=2))
    _document(c, kind="DEF-14A")
    _run(run_store, "extraction_1", [a, b], {a: []}, started=NOW - timedelta(days=1), status="partially_completed", cost=1.0)
    plan = client.get(f"{ESG}/run-plan").json()
    assert (_companies(plan, "all"), _companies(plan, "new"), _companies(plan, "failed")) == ([a, b], [b], [b])
    assert (plan["scopes"]["all"]["documents"], plan["cost_per_company_usd"], plan["scopes"]["all"]["expected_cost_usd"]) == (2, 1.0, 2.0)
    _document(a)
    assert _companies(client.get(f"{ESG}/run-plan").json(), "new") == [a, b]


def test_a_report_the_run_itself_registered_is_not_new(client, run_store):
    a = _company("Alpha")
    client.patch(ESG, json={"universe": [a]})
    found = _document(a, seen=NOW)
    _run(run_store, "extraction_1", [a], {a: []}, started=NOW - timedelta(hours=1), read={a: [found]})
    assert _companies(client.get(f"{ESG}/run-plan").json(), "new") == []


def _ready(client, settings, names=("Alpha", "Beta")) -> list[str]:
    ids = [_company(n) for n in names]
    client.patch(ESG, json={"universe": ids})
    _copy(client, _source(settings))
    for i in ids:
        _document(i)
    return ids


def test_a_start_runs_the_projects_companies_and_a_second_waits(client, settings, run_store, starts):  # AC-15, AC-16
    a, b = _ready(client, settings)
    outside = client.post(f"{ESG}/runs", json={"scope": "all", "company_ids": [_company("Zeta")]})
    assert outside.status_code == 422 and client.post(f"{ESG}/runs", json={"scope": "new", "company_ids": [a]}).status_code == 422
    started = client.post(f"{ESG}/runs", json={"scope": "all"})
    assert started.status_code == 201
    manifest = run_store.load_manifest(started.json()["run_id"])
    project = client.get(ESG).json()
    assert (manifest.company_count, manifest.params["project_id"], manifest.params["project_rev"], manifest.params["schema_version"]) == (
        2, "esg", project["rev"], "esg__sch_src:v1")
    assert manifest.params["document_kinds"] == ["10-K", "annual_report", "sustainability_report"] and "project_addon" not in manifest.params
    assert [str(c.entity_id) for c in run_store.load_companies(manifest.run_id)] == [a, b]
    again = client.post(f"{ESG}/runs", json={"scope": "all"})
    assert (again.status_code, again.json()["detail"]) == (409, "A run of this project is still going.")


def test_a_run_start_looks_the_lists_up_again(client, settings, starts):  # AC-5
    a, b, d = _ready(client, settings, ("Alpha", "Beta", "Delta"))
    _hold("P", "2026-12-01", [a, b])
    client.put(f"{ESG}/setup", json={"sources": [{"kind": "list", "id": "portfolio:P"}]})
    _hold("P", "2026-12-02", [b, d])
    assert client.post(f"{ESG}/runs", json={"scope": "all"}).status_code == 201
    assert client.get(ESG).json()["universe"] == [b, d]


def test_two_starts_at_once_give_one_run(client, settings, run_store, starts):  # AC-86
    _ready(client, settings)
    client.put(f"{ESG}/setup", json={"auto_run": True})
    with ThreadPoolExecutor(4) as pool:
        by_hand = [pool.submit(client.post, f"{ESG}/runs", json={"scope": "all"}) for _ in range(3)]
        automatic = pool.submit(project_pass, settings, run_store)
        codes = [f.result().status_code for f in by_hand]
    assert set(codes) <= {201, 409} and codes.count(201) + len(automatic.result()) == 1
    assert len(run_store.extraction_runs()) == 1


def test_a_resumed_run_waits_for_the_one_that_is_going(client, settings, run_store, starts):  # AC-86
    [a] = _ready(client, settings, ("Alpha",))

    def end(run_id: str, status: str) -> None:
        with transaction() as s:
            s.execute(text("UPDATE jobs SET status = 'done'"))
            s.execute(update(Run).where(Run.run_id == run_id).values(status=status))

    old = client.post(f"{ESG}/runs", json={"scope": "all"}).json()["run_id"]
    end(old, "cancelled")
    started = client.post(f"{ESG}/runs", json={"scope": "all"}).json()["run_id"]
    refused = client.post(f"/api/runs/{old}/resume")
    assert (refused.status_code, refused.json()["detail"]) == (409, "A run of this project is still going.")
    end(started, "completed")
    assert client.post(f"/api/runs/{old}/resume").status_code < 300
    # no worker took it yet, so it still reads as cancelled: a start waits for it all the same
    assert client.post(f"{ESG}/runs", json={"scope": "all"}).status_code == 409


def test_a_failed_company_is_not_read_again_for_the_report_its_run_registered(client, settings, run_store, starts):  # AC-103
    [a] = _ready(client, settings, ("Alpha",))
    client.put(f"{ESG}/setup", json={"auto_run": True})
    _run(run_store, "extraction_1", [a], {}, started=NOW - timedelta(hours=1), status="partially_completed")
    _document(a, seen=NOW - timedelta(minutes=30))
    run_store.append_error("extraction_1", {"company_id": _key(a), "name": "Alpha", "error": "boom"})
    assert project_pass(settings, run_store) == []
    _document(a, seen=datetime.now(UTC) + timedelta(minutes=5))
    assert len(project_pass(settings, run_store)) == 1


def test_the_hourly_turn_follows_the_lists(client, settings, run_store):  # AC-6
    a, b, d = _company("Alpha"), _company("Beta"), _company("Delta")
    _hold("P", "2026-12-01", [a, b])
    client.put(f"{ESG}/setup", json={"sources": [{"kind": "list", "id": "portfolio:P"}]})
    _hold("P", "2026-12-02", [b, d])
    assert project_pass(settings, run_store) == []
    assert client.get(ESG).json()["universe"] == [b, d]


def test_the_hourly_turn_reads_new_reports_only_when_asked_to(client, settings, run_store, starts):  # AC-17, AC-103
    a, b = _ready(client, settings)
    _run(run_store, "extraction_1", [a], {a: []}, started=NOW + timedelta(minutes=1))
    assert project_pass(settings, run_store) == []
    client.put(f"{ESG}/setup", json={"auto_run": True})
    [run_id] = project_pass(settings, run_store)
    manifest = run_store.load_manifest(run_id)
    assert ([str(c.entity_id) for c in run_store.load_companies(run_id)], manifest.params["started_by_name"]) == ([b], "New report")
    with transaction() as s:
        s.execute(text("UPDATE jobs SET status = 'failed'"))
        s.execute(update(Run).where(Run.run_id == run_id).values(status="failed", created_at=NOW + timedelta(minutes=2), updated_at=NOW + timedelta(minutes=2)))
    assert _companies(client.get(f"{ESG}/run-plan").json(), "new") == [b]
    assert project_pass(settings, run_store) == []  # b failed and has no newer report: only a person runs it again
    _document(b, seen=NOW + timedelta(minutes=3))
    assert len(project_pass(settings, run_store)) == 1


def test_an_uploaded_report_counts_at_once(client, settings, tmp_path):  # AC-104
    settings.documents_dir = tmp_path / "documents"
    content = DocumentContentStore(tmp_path / "store", dsn=settings.postgres_dsn)
    app.dependency_overrides[get_document_content_store] = lambda: content
    with transaction() as s:  # a company no list or report has named yet
        from arp.db.models import Company

        company = Company(name="Nameless")
        s.add(company)
        s.flush()
        c = str(company.id)
    client.patch(ESG, json={"universe": [c]})
    try:
        answer = client.post(f"{ESG}/documents", data={"company_id": c, "doc_type": "annual_report"}, files={"file": ("r.txt", b"Report 2025")})
        refused = client.post(f"{ESG}/documents", data={"company_id": _company("Zeta"), "doc_type": "annual_report"}, files={"file": ("r.txt", b"x")})
    finally:
        app.dependency_overrides.pop(get_document_content_store)
    assert (answer.status_code, answer.json()["company_id"], refused.status_code) == (201, c, 422)
    plan = client.get(f"{ESG}/run-plan").json()
    assert (_companies(plan, "all"), _companies(plan, "new")) == ([c], [c])


async def test_a_project_run_reads_only_its_kinds():
    class Inner:
        async def fetch_all(self, company, doc_types=None):
            return doc_types

    registry = DocumentsOfKinds(Inner(), [DocType.ANNUAL_REPORT])
    company = CompanyRef(company_id="a", name="A")
    assert await registry.fetch_all(company) == [DocType.ANNUAL_REPORT]
    assert await registry.fetch_all(company, [DocType.PROXY_DEF14A]) == []


# --- results ---------------------------------------------------------------------------------------------------------


def test_an_approved_value_stays_until_a_person_decides_the_newer_one(client, settings, run_store):  # AC-18
    [a] = _ready(client, settings, ("Alpha",))
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 10)]}, started=NOW - timedelta(days=3))
    _decide(run_store, "extraction_1", a, "f1", at=NOW - timedelta(days=2))
    _run(run_store, "extraction_2", [a], {a: [_field("f1", 12, route="review")]}, started=NOW - timedelta(days=1))

    def cell():
        shown = client.get(f"{ESG}/results").json()["rows"][0]["values"]["esg__f1"]
        return shown["value"], shown["status"]

    assert cell() == (10, "approved")
    _decide(run_store, "extraction_2", a, "f1", at=NOW)
    assert cell() == (12, "approved")


def test_the_matrix_shows_the_years_back_from_the_default_year_and_the_later_ones(client, settings, run_store):  # AC-19, AC-87
    b, a = _ready(client, settings, ("Beta", "Alpha"))
    _run(run_store, "extraction_1", [a, b], {a: [_field("f1", 1), *(_field(f, 2, year=y) for y in (2024, 2023) for f in ("f1", "f2"))],
                                             b: [_field("f1", 3, year=2024)]})
    table = client.get(f"{ESG}/matrix", params={"years": 1}).json()
    assert (table["years"], table["default_year"]) == ([2025, 2024], 2024)
    assert [c["company_id"] for c in table["companies"]] == [b, a] and "sector" in table["companies"][0]
    assert [f["source_field_id"] for f in table["fields"]] == ["f1", "f2"] and {c["year"] for c in table["cells"]} == {2025, 2024}
    _decide(run_store, "extraction_1", a, "f1", year=2024)
    assert client.post(f"{ESG}/datasets", json={}).json()["year"] == 2024
    assert client.get(f"{ESG}/matrix", params={"years": 6}).status_code == 422


def _computed_source(settings, formula: str = "sum") -> DataPointSchema:
    field = {"description": "d", "data_type": "number", "extraction_instructions": "Look", "unit": "t"}
    body = {"schema_id": "sch_src", "name": "Source", "fields": [
        {"field_id": "f1", "name": "F1", **field}, {"field_id": "f2", "name": "F2", **field},
        {"field_id": "f3", "name": "F3", **field, "computed_from": {"formula": formula, "inputs": ["f1", "f2"]},
         **({"data_type": "boolean", "unit": None} if formula == "all_found" else {})}]}
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = registry.save(DataPointSchema.model_validate(body))
    return registry.release(saved.schema_id, saved.version, "approver")


def test_a_computed_value_stands_only_on_settled_inputs(client, settings, run_store):  # AC-84
    a = _company("Alpha")
    client.patch(ESG, json={"universe": [a]})
    ref = client.post(f"{ESG}/schema", json={"from": {"schema_id": _computed_source(settings).schema_id, "version": 1}}).json()["schema_ref"]
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 1), _field("f2", 2), _field("f3", 3)]})
    run_store.put_input("extraction_1", "schema", SchemaRegistry(settings.postgres_dsn).get(**ref).model_dump(mode="json"))

    def status():
        return next(c["status"] for c in client.get(f"{ESG}/matrix").json()["cells"] if c["field_id"] == "esg__f3")

    _decide(run_store, "extraction_1", a, "f1")
    assert status() == "unreviewed"
    assert [v["field_id"] for v in client.post(f"{ESG}/datasets", json={}).json()["values"]] == ["esg__f1"]
    _decide(run_store, "extraction_1", a, "f2")
    assert status() == "calculated"
    assert client.post(f"{ESG}/datasets", json={}).json()["counts"] == {"approved": 3, "not_disclosed": 0, "open": 0}


def _used(**inputs) -> dict:
    return {"computed_used": [{"field_id": f"esg__{k}", "period_end": "2025-12-31", "value": v, "unit": "t"} for k, v in inputs.items()]}


def test_a_computed_value_is_made_of_the_values_shown_beside_it(client, settings, run_store):  # AC-84
    a = _company("Alpha")
    client.patch(ESG, json={"universe": [a]})
    ref = client.post(f"{ESG}/schema", json={"from": {"schema_id": _computed_source(settings).schema_id, "version": 1}}).json()["schema_ref"]

    def shown():
        cell = next(c for c in client.get(f"{ESG}/matrix").json()["cells"] if c["field_id"] == "esg__f3")
        return cell["value"], cell["status"]

    _run(run_store, "extraction_1", [a], {a: [_field("f1", 1), _field("f2", 2), _field("f3", 3, **_used(f1=1, f2=2))]}, started=NOW - timedelta(hours=1))
    _decide(run_store, "extraction_1", a, "f1")
    _decide(run_store, "extraction_1", a, "f2")
    _run(run_store, "extraction_2", [a], {a: [_field("f1", 200), _field("f2", 2), _field("f3", 202, **_used(f1=200, f2=2))]})
    for run in ("extraction_1", "extraction_2"):
        run_store.put_input(run, "schema", SchemaRegistry(settings.postgres_dsn).get(**ref).model_dump(mode="json"))
    assert shown() == (3, "calculated")  # 202 was made from a 200 nobody approved
    assert client.get(f"{ESG}/results").json()["rows"][0]["values"]["esg__f3"]["value"] == 3
    _decide(run_store, "extraction_1", a, "f1", decision="correct", corrected_value={"value": 50}, at=NOW + timedelta(minutes=1), step="resolution")
    assert shown() == (202, "unreviewed")  # neither fits 50 + 2
    assert [v["field_id"] for v in client.post(f"{ESG}/datasets", json={}).json()["values"]] == ["esg__f1", "esg__f2"]
    _decide(run_store, "extraction_2", a, "f3", decision="correct", corrected_value={"value": 52}, at=NOW + timedelta(minutes=2), step="resolution")
    assert shown() == (52, "calculated")  # a person wrote the total after its inputs were decided
    _decide(run_store, "extraction_1", a, "f2", decision="correct", corrected_value={"value": 9}, at=NOW + timedelta(minutes=3), step="resolution")
    assert shown() == (52, "unreviewed")


def _computed_project(client, settings, formula: str) -> dict:
    a = _company("Alpha")
    client.patch(ESG, json={"universe": [a]})
    ref = client.post(f"{ESG}/schema", json={"from": {"schema_id": _computed_source(settings, formula).schema_id, "version": 1}}).json()["schema_ref"]
    return {"company": a, "schema": SchemaRegistry(settings.postgres_dsn).get(**ref).model_dump(mode="json")}


def _total(client) -> tuple:
    cell = next(c for c in client.get(f"{ESG}/matrix").json()["cells"] if c["field_id"] == "esg__f3")
    return cell["value"], cell["status"]


def test_a_no_falls_once_the_missing_input_is_found(client, settings, run_store):  # AC-84
    made = _computed_project(client, settings, "all_found")
    a = made["company"]
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 1), _field("f2", None), _field("f3", False, **_used(f1=1))]}, started=NOW - timedelta(hours=1))
    run_store.put_input("extraction_1", "schema", made["schema"])
    _decide(run_store, "extraction_1", a, "f1")
    assert _total(client) == (False, "unreviewed")  # nobody confirmed that f2 is missing
    _decide(run_store, "extraction_1", a, "f3")
    assert _total(client) == (False, "calculated")
    _run(run_store, "extraction_2", [a], {a: [_field("f2", 7)]})
    _decide(run_store, "extraction_2", a, "f2")
    assert _total(client) == (False, "unreviewed")


def test_an_open_newer_total_does_not_replace_one_that_fits(client, settings, run_store):  # AC-84
    made = _computed_project(client, settings, "sum")
    a = made["company"]
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 1), _field("f2", 2), _field("f3", 3, **_used(f1=1, f2=2))]}, started=NOW - timedelta(hours=1))
    _run(run_store, "extraction_2", [a], {a: [_field("f1", 8, route="review"), _field("f2", 2), _field("f3", 10, route="review", **_used(f1=8, f2=2))]})
    for run in ("extraction_1", "extraction_2"):
        run_store.put_input(run, "schema", made["schema"])
    assert _total(client) == (10, "needs_you")
    for f in ("f1", "f2"):
        _decide(run_store, "extraction_1", a, f)
    assert _total(client) == (3, "calculated")


def test_a_year_of_misses_is_not_the_year_shown(client, settings, run_store):  # AC-87
    [a] = _ready(client, settings, ("Alpha",))
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 1, year=2024), _field("f1", None), _field("f2", None)]})
    assert client.get(f"{ESG}/matrix").json()["default_year"] == client.get(f"{ESG}/results").json()["year"] == 2024


# --- datasets --------------------------------------------------------------------------------------------------------


def test_a_dataset_version_keeps_what_was_approved_then(client, settings, run_store):  # AC-23, AC-24, AC-25, AC-27
    a, b = _ready(client, settings)
    refused = client.post(f"{ESG}/datasets", json={})
    assert (refused.status_code, refused.json()["detail"]) == (409, "No approved value to hand over.")
    cited = {"citations": [{"doc_id": "d", "doc_type": "annual_report", "quote": "ten", "page": 4, "grounded": True}]}
    _run(run_store, "extraction_1", [a, b], {a: [_field("f1", 10, **cited), _field("f2", "=1+1")], b: [_field("f1", None, route="review"), _field("f2", 5)]})
    _decide(run_store, "extraction_1", a, "f1")
    _decide(run_store, "extraction_1", a, "f2")
    _decide(run_store, "extraction_1", b, "f1", decision="reject", reason_code="not_disclosed")
    first = client.post(f"{ESG}/datasets", json={})
    assert first.status_code == 201
    body = first.json()
    assert (body["version"], body["counts"], len(body["values"])) == (1, {"approved": 2, "not_disclosed": 1, "open": 1}, 3)
    assert {k: body["values"][0][k] for k in ("value", "page", "quote", "reviewer")} == {"value": 10, "page": 4, "quote": "ten", "reviewer": "Ana"}
    _decide(run_store, "extraction_1", a, "f1", decision="correct", corrected_value={"value": 11}, at=NOW + timedelta(minutes=1), step="resolution")
    assert client.post(f"{ESG}/datasets", json={}).json()["values"][0]["value"] == 11
    assert body.pop("data_hub") == {"state_name": "New state"}  # it waits in the Data Hub, without a date of its own
    assert client.get(f"{ESG}/datasets/1").json() == body
    listed = client.get(f"{ESG}/datasets").json()["datasets"]
    assert [d["version"] for d in listed] == [2, 1] and "values" not in listed[0]
    header, _, formula, *_ = client.get(f"{ESG}/datasets/1.csv").text.splitlines()
    assert header == "company_id,company,field,value,unit,status,page,quote,reviewer" and formula.split(",")[3] == "'=1+1"
    assert client.get(f"{ESG}/datasets/3").status_code == 404


def test_two_datasets_at_once_get_two_versions(client, settings, run_store):  # AC-26
    [a] = _ready(client, settings, ("Alpha",))
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 10)]})
    _decide(run_store, "extraction_1", a, "f1")
    with ThreadPoolExecutor(4) as pool:
        versions = [r.json()["version"] for r in pool.map(lambda _: client.post(f"{ESG}/datasets", json={}), range(4))]
    assert sorted(versions) == [1, 2, 3, 4]


# --- the schema of Design Studio -------------------------------------------------------------------------------------


def _version_two(settings, change) -> None:
    """`change(body)` edits the source schema, which is then released as version 2."""
    registry = SchemaRegistry(settings.postgres_dsn)
    body = registry.get("sch_src", 1).model_dump(mode="json")
    change(body)
    for f in body["fields"]:
        if f["field_id"] == "f1":
            f["version"], f["status"] = 2, "draft"
    saved = registry.save(DataPointSchema.model_validate(body))
    registry.release(saved.schema_id, saved.version, "approver")


def _added(field_id: str, **more) -> dict:
    return {"field_id": field_id, "name": field_id.upper(), "description": "d", "data_type": "number", "extraction_instructions": "New", "unit": "t", **more}


def _new_text_and(*added: dict):
    def change(body: dict) -> None:
        body["fields"][0]["extraction_instructions"] = "Look twice"
        body["fields"] += added

    return change


def _project_schema(client, settings) -> dict:
    return {f.source_field_id: f for f in SchemaRegistry(settings.postgres_dsn).get(**client.get(ESG).json()["schema_ref"]).fields}


def test_chosen_changes_of_the_source_are_taken_over(client, settings):  # AC-20, AC-21
    _copy(client, _source(settings))
    client.put(f"{ESG}/schema/rules", json={"fields": {"esg__f1": {"check_config": {"max_value": 80}}}})
    _version_two(settings, _new_text_and(_added("f3")))
    found = client.get(f"{ESG}/schema/compare").json()
    assert (found["taken_version"], found["newest_version"], found["same"]) == (1, 2, 1)
    assert [(f["source_field_id"], f["change"], f["project_text"], f["source_text"]) for f in found["fields"]] == [
        ("f1", "changed", "Look", "Look twice"), ("f3", "added", None, "New")]
    before = client.get(ESG).json()["schema_ref"]["version"]
    project = client.post(f"{ESG}/schema/take", json={"version": 2, "source_field_ids": ["f1", "f3"]}).json()
    assert (project["schema_ref"]["version"], project["source_schema_ref"]["version"]) == (before + 1, 2)
    fields = _project_schema(client, settings)
    assert (fields["f1"].extraction_instructions, fields["f1"].check_config.max_value, fields["f3"].field_id) == ("Look twice", 80, "esg__f3")
    assert all(f.status == "released" for f in fields.values()) and client.get(f"{ESG}/schema/compare").json()["fields"] == []


def test_a_change_nobody_chose_stays_on_offer(client, settings):  # AC-22
    _copy(client, _source(settings))
    _version_two(settings, _new_text_and(_added("f3")))
    client.post(f"{ESG}/schema/take", json={"version": 2, "source_field_ids": ["f3"]})
    assert _project_schema(client, settings)["f1"].extraction_instructions == "Look"
    assert [f["source_field_id"] for f in client.get(f"{ESG}/schema/compare").json()["fields"]] == ["f1"]


def test_a_project_moves_to_a_newer_version_of_its_own_schema(client, settings):  # schema-template, AC-33
    _copy(client, _source(settings))
    registry = SchemaRegistry(settings.postgres_dsn)
    own = client.get(ESG).json()["schema_ref"]
    client.put(f"{ESG}/review-rules", json={"always_review_fields": ["esg__f1", "esg__f2"]})
    first = registry.get(**own)
    f1 = first.fields[0].model_copy(update={"extraction_instructions": "Look twice", "version": first.fields[0].version + 1, "status": "draft", "effective_from": None})
    draft = registry.save(first.model_copy(update={"fields": [f1]}))
    use = {"version": draft.version}
    assert (client.post(f"{ESG}/schema/version", json=use).status_code, client.post(f"{ESG}/schema/version", json={"version": 99}).status_code) == (422, 404)
    registry.release(draft.schema_id, draft.version, released_by="a")
    project = client.post(f"{ESG}/schema/version", json=use).json()
    assert project["schema_ref"] == {"schema_id": own["schema_id"], "version": draft.version}
    assert project["review"]["always_review_fields"] == ["esg__f1"]  # it forgets the field the version no longer has


def test_two_people_taking_changes_at_once_give_a_conflict(client, settings, monkeypatch):  # AC-85
    _copy(client, _source(settings))
    _version_two(settings, _new_text_and())

    def taken(*_, **__):
        raise ValueError("version 2 of esg__f1 is released")

    monkeypatch.setattr(SchemaRegistry, "release", taken)
    answer = client.post(f"{ESG}/schema/take", json={"version": 2, "source_field_ids": ["f1"]})
    assert (answer.status_code, answer.json()["detail"]) == (409, "The project's schema changed. Reload and take the changes again.")


def test_take_refuses_what_would_not_hold_together(client, settings):  # AC-85
    _copy(client, _source(settings))
    _version_two(settings, _new_text_and(_added("f3", check_config={"le_of": ["f4"]}), _added("f4")))
    before = client.get(ESG).json()
    for body, code, detail in (
        ({"version": 1, "source_field_ids": ["f1"]}, 409, "Design Studio has a newer version."),
        ({"version": 2, "source_field_ids": ["f2"]}, 422, "Unknown field."),
        ({"version": 2, "source_field_ids": ["f3"]}, 422, "Take F4 too.")):
        answer = client.post(f"{ESG}/schema/take", json=body)
        assert (answer.status_code, answer.json()["detail"]) == (code, detail)
    assert client.get(ESG).json() == before


def test_a_removed_field_leaves_with_its_review_rule_unless_another_reads_it(client, settings):  # decision 10
    _copy(client, _source(settings))
    client.put(f"{ESG}/review-rules", json={"sample_pct": 0, "always_review_fields": ["esg__f2"]})
    store.update_project("esg", "ben", setup=lambda s: s.model_copy(update={"revenue_share_fields": {"grid": "esg__f2"}}))

    def drop_both(body: dict) -> None:
        body["fields"] = [_added("f3")]

    _version_two(settings, drop_both)
    refused = client.post(f"{ESG}/schema/take", json={"version": 2, "source_field_ids": ["f1"]})
    assert (refused.status_code, refused.json()["detail"]) == (422, "F1 is still used by F2.")
    project = client.post(f"{ESG}/schema/take", json={"version": 2, "source_field_ids": ["f1", "f2", "f3"]}).json()
    assert (project["review"]["always_review_fields"], project["setup"]["revenue_share_fields"]) == ([], {})
    assert list(_project_schema(client, settings)) == ["f3"]
