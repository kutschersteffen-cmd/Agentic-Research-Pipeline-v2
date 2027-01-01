"""Object types (spec page-reading-fact-vocabulary, slice 4) in a stored run: facts, review, the next run and a resume."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from arp.api.main import app
from arp.config import Settings
from arp.db import trace_store
from arp.db.fields import SchemaRegistry
from arp.db.models import CompanyFact, ReviewItem
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects.schema_copy import build_copy
from arp.extraction import object_extraction
from arp.extraction.field_requests import request_fields
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.ingestion.registry import DocumentSourceRegistry
from arp.orchestration.resume import resume_run
from arp.platform.trace import get_trace_recorder, register_trace_recorder
from arp.schemas.object_types import ObjectType
from tests.test_extraction_pipeline import _FixedDocSource
from tests.test_object_types import (
    COMPANY,
    EMISSIONS,
    GROSS,
    REPORT,
    SCOPE1,
    _fact,
    _gross,
    _Models,
    _net,
    _object,
    _schema,
    _spec,
)

pytestmark = pytest.mark.usefixtures("pg", "reads_passages")

PROJECT = ObjectType(type_id="project", name="Project", description="One project.", search_queries=["Lengfurt site"])
CAPEX = _spec("fc_project_capex", "project", name="Lengfurt project figure")
TWO_TYPES = _schema(SCOPE1, CAPEX, types=(EMISSIONS, PROJECT))
CAPEX_FACT = _fact(0.8, "Lengfurt site emitted 0.8 Mt CO2e", "fc_project_capex", None, page=3)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", gemini_api_key="unused", evidence_profile="fulltext", runs_dir=tmp_path / "runs",
                    cache_dir=tmp_path / "cache", documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc")


def _answers(reading, prompt):
    if "Object type: Project" in prompt:
        return [_object(CAPEX_FACT, name="Lengfurt Plant")]
    return [_object(_gross(), _net())]


async def _run(settings, schema, llm, *, audited=True):
    store, registry = RunStore(settings.postgres_dsn, settings.runs_dir), SchemaRegistry(settings.postgres_dsn)
    saved = registry.save(schema)
    registry.release(saved.schema_id, saved.version)
    for f in saved.fields if audited else []:
        registry.record_first_audit(f.field_id, f.version, "auditor")
    run_id = create_extraction_run(saved, [COMPANY], settings, store)
    await execute_extraction_run(run_id, saved, [COMPANY], llm=llm, verifier_llm=llm, settings=settings, run_store=store,
                                 registry=DocumentSourceRegistry([_FixedDocSource([REPORT])]))
    return store, run_id


async def test_each_fact_is_a_current_fact_of_its_own(settings):  # AC-34
    store, run_id = await _run(settings, _schema(SCOPE1), _Models(_answers))
    with transaction() as s:
        facts = {f.basis: float(f.canonical_value) for f in s.scalars(select(CompanyFact).where(CompanyFact.valid_to.is_(None)))}
        assert s.scalars(select(ReviewItem)).all() == []
    assert facts == {"object:emissions:group:level=group:net=gross:gas=co2e": pytest.approx(61_300_000),
                     "object:emissions:group:level=group:net=net:gas=co2e": pytest.approx(55_000_000)}


async def test_a_decision_on_one_fact_leaves_the_other_open(settings):  # AC-43
    store, run_id = await _run(settings, _schema(SCOPE1), _Models(_answers), audited=False)
    client = TestClient(app)
    items = {i["item_key"]: i for i in client.get("/api/review/items").json()["items"]}
    gross, net = sorted(items)
    assert gross.endswith(":fc_scope1_t:2025-12-31|object|emissions|group|level=group|net=gross|gas=co2e")
    context = client.get(f"/api/review/runs/{run_id}/items/{gross}/context")
    assert context.status_code == 200, context.text
    shown = client.get(f"/api/walkthrough/runs/{run_id}/companies/c1", params={"item": "fc_scope1_t",
        "period_end": "2025-12-31", "basis": "object:emissions:group:level=group:net=net:gas=co2e"}).json()
    assert [r["value"] for r in shown["rows"]] == [55.0] and shown["recorded"]  # AC-43's other row, not the first of the period
    done = client.post(f"/api/review/runs/{run_id}/items/{gross}/decision", json={
        "decision": "approve", "reason_code": "confirmed", "context_etag": context.json()["etag"]})
    assert done.status_code == 200, done.text
    states = {i["item_key"]: i["state"] for i in client.get("/api/review/items").json()["items"]}
    assert states.get(net) == "pending" and states.get(gross) != "pending"


async def test_the_next_run_names_the_known_objects(settings):  # AC-44, AC-45c
    llm = _Models(_answers)
    await _run(settings, TWO_TYPES, llm)
    llm.calls, llm.prompts = [], []

    def renamed(_reading, prompt):
        if "Object type: Project" in prompt:
            return [_object(CAPEX_FACT, name="Lengfurt works", same_as="lengfurt-plant")]
        return [_object(_gross(), same_as="lengfurt-plant")]  # known, but not to this type

    llm.answer = renamed
    store, run_id = await _run(settings, TWO_TYPES, llm)
    assert sorted(llm.calls) == ["ObjectReading"] * 2 + ["ObjectSecondReading"] * 2  # read again, not reused
    known = {p.split("Object type: ")[1].split("\n")[0]: p.split("Known objects: ")[1].split("\n")[0] for p in llm.prompts}
    assert known == {"Project": "lengfurt-plant", "Emissions": "group"}
    rows = {f["field_id"]: f for f in store.read_results(run_id)[0]["fields"]}
    assert (rows["fc_project_capex"]["basis"], rows["fc_project_capex"]["object_name"]) == ("object:project:lengfurt-plant", "Lengfurt works")
    assert rows["fc_scope1_t"]["basis"].startswith("object:emissions:group:")


@pytest.fixture
def recorder():
    before = get_trace_recorder()
    register_trace_recorder(trace_store.PostgresTraceRecorder())
    yield
    register_trace_recorder(before)


async def test_a_resume_reads_only_the_type_that_is_missing(settings, recorder, monkeypatch):  # AC-45d
    real = object_extraction.object_evidence

    def stopped(object_type, *args):
        if object_type.type_id == "project":
            raise RuntimeError("stopped")
        return real(object_type, *args)

    llm = _Models(_answers)
    monkeypatch.setattr(object_extraction, "object_evidence", stopped)
    store, run_id = await _run(settings, TWO_TYPES, llm)
    assert store.read_results(run_id) == [] and llm.calls == ["ObjectReading", "ObjectSecondReading"]
    monkeypatch.setattr(object_extraction, "object_evidence", real)
    llm.calls, llm.prompts = [], []
    await resume_run(run_id, settings=settings, run_store=store, registry=DocumentSourceRegistry([_FixedDocSource([REPORT])]),
                     llm=llm, verifier_llm=llm)
    assert llm.calls == ["ObjectReading", "ObjectSecondReading"] and all("Object type: Project" in p for p in llm.prompts)
    assert [f["field_id"] for f in store.read_results(run_id)[0]["fields"]] == ["fc_scope1_t", "fc_scope1_t", "fc_project_capex"]


async def test_asking_for_a_field_reads_only_its_object_type(settings):
    llm = _Models(_answers)
    found, _ = await request_fields(COMPANY, TWO_TYPES, ["fc_scope1_t"], documents=[REPORT], registry=DocumentSourceRegistry([]),
                                    llm=llm, settings=settings)
    assert found["fc_scope1_t"].citations[0].quote == GROSS and llm.calls == ["ObjectReading"]  # no verifier: nothing confirms


# --- The schema register ---


def test_a_wrong_object_type_is_a_422_that_names_it():  # AC-31
    client = TestClient(app)
    body = _schema(SCOPE1).model_dump(mode="json")
    body["object_types"].append(PROJECT.model_dump(mode="json"))
    refused = client.post("/api/extraction/schemas", json=body)
    assert refused.status_code == 422 and "project" in refused.text


def test_another_query_is_another_version():  # AC-31a
    client = TestClient(app)
    first = client.post("/api/extraction/schemas", json=_schema(SCOPE1).model_dump(mode="json")).json()
    assert client.post("/api/extraction/schemas", json=first).json()["version"] == first["version"]
    changed = {**first, "object_types": [{**first["object_types"][0], "search_queries": ["direct emissions"]}]}
    second = client.post("/api/extraction/schemas", json=changed).json()
    stored = client.get(f"/api/extraction/schemas/{first['schema_id']}").json()
    assert (second["version"], stored["object_types"][0]["search_queries"]) == (first["version"] + 1, ["direct emissions"])


def test_a_project_copy_keeps_the_object_types():  # AC-48
    copy = build_copy("esg", "ESG", TWO_TYPES)
    assert copy.object_types == TWO_TYPES.object_types
    assert [(f.field_id, f.object_type) for f in copy.fields] == [("esg__fc_scope1_t", "emissions"), ("esg__fc_project_capex", "project")]
