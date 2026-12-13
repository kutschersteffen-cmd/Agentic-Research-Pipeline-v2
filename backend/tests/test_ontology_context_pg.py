"""ontology-context slice 3: the read capability `ontology_context` (rows AC-43 to AC-48, AC-47b to AC-47h).

Real Postgres through the app's router; the taxonomy sits on a file-backed TaxonomyStore, its graph, the runs and the
exposure rows are inserted straight into the tables (like test_theme_exposures_pg).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import arp.db.models as m
from arp.agent import sandbox
from arp.agent import tool_router as sandbox_tools
from arp.api import deps
from arp.api.auth import current_user
from arp.api.main import app
from arp.db.postgres_models import (
    BomLineModel,
    BomModel,
    CompanyThemeExposureModel,
    ThemeGraphEdgeModel,
    ThemeGraphModel,
    ThemeGraphNodeModel,
    ThemeNodeCodeModel,
)
from arp.db.session import transaction
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from tests.conftest import PRINCIPAL

URL = "/api/semantic/query/ontology-context"
USAGE = "give company_id, or taxonomy_id with version and node_id"
NOW = datetime(2026, 12, 13, tzinfo=UTC)
ITEM = {"sources": [], "status": "approved", "proposer": {"kind": "user", "id": "u1"}, "proposed_at": NOW,
        "reviewed_by": "u2", "reviewed_at": NOW, "methodology_version": "v1"}


class World:
    def __init__(self, client: TestClient, tid: str, run_store) -> None:
        self.client, self.tid, self.run_store = client, tid, run_store

    def post(self, body: dict):
        return self.client.post(URL, json=body)

    def node(self, node_id: str, version: int = 1) -> dict:
        return {"taxonomy_id": self.tid, "version": version, "node_id": node_id}

    def run(self, run_id: str, minutes: int, version: int = 1) -> None:
        self.run_store.save_manifest(RunManifest(
            run_id=run_id, run_type="theme", status=JobStatus.COMPLETED, created_at=(NOW + timedelta(minutes=minutes)).isoformat(),
            params={"taxonomy_id": self.tid, "taxonomy_version": version}))

    def company(self, name: str = "Alpha", restricted: bool = False) -> uuid.UUID:
        with transaction() as s:
            company = m.Company(name=name, is_restricted=restricted)
            s.add(company)
            s.flush()
            return company.id

    def expose(self, company_id, run_id: str, node_id: str, verdict: str = "include", share=0.34, version: int = 1, **extra):
        with transaction() as s:
            s.add(CompanyThemeExposureModel(
                company_id=company_id, run_id=run_id, taxonomy_id=self.tid, taxonomy_version=version, node_id=node_id,
                activity_id=node_id, verdict=verdict, exposure_estimate="significant", share=share, basis="reported",
                **extra))


def _graph(s, tid: str, version: int = 1) -> None:
    """Theme `th`, approved activity `a1` and products `p1`, proposed product `q1`; th -> a1 (INCLUDES_ACTIVITY),
    a1 -> p1 (PRODUCES), a1 -> q1 (PRODUCES, proposed)."""
    s.add(ThemeGraphModel(taxonomy_id=tid, taxonomy_version=version, created_by="test"))
    s.flush()
    for node_id, kind, name, status in (("th", "Theme", "Electrification", "approved"),
                                        ("a1", "BusinessActivity", "EV manufacturing", "approved"),
                                        ("p1", "ProductTechnology", "Inverter", "approved"),
                                        ("q1", "ProductTechnology", "Charger", "proposed")):
        s.add(ThemeGraphNodeModel(taxonomy_id=tid, taxonomy_version=version, node_id=node_id, kind=kind, name=name,
                                  definition=f"{name} def", activity_id="act_ev" if node_id == "a1" else None,
                                  **{**ITEM, "status": status}))
    s.flush()
    for edge_id, relation, a, b, status in (("e1", "INCLUDES_ACTIVITY", "th", "a1", "approved"),
                                            ("e2", "PRODUCES", "a1", "p1", "approved"),
                                            ("e3", "PRODUCES", "a1", "q1", "proposed")):
        s.add(ThemeGraphEdgeModel(taxonomy_id=tid, taxonomy_version=version, edge_id=edge_id, relation=relation,
                                  from_node_id=a, to_node_id=b, geography=[], **{**ITEM, "status": status}))


@pytest.fixture
def world(pg, run_store, tmp_path, monkeypatch):
    store = TaxonomyStore(tmp_path / "tax")
    taxonomy = store.create("Electrification", ThemeDefinition(name="Electrification", description="Shift.", activities=[]),
                            DerivationMethod.MANUAL)
    app.dependency_overrides.update({deps.get_taxonomy_store: lambda: store, current_user: lambda: PRINCIPAL})
    monkeypatch.setattr("arp.domains.rd_lab.semantic.TaxonomyStore", lambda *_a, **_k: store)
    with transaction() as s:
        _graph(s, taxonomy.taxonomy_id)
    yield World(TestClient(app), taxonomy.taxonomy_id, run_store)
    app.dependency_overrides.clear()


def _approved_code(w: World, node_id: str, scheme="NACE2.1", code="27.11", match="exact") -> None:
    with transaction() as s:
        if s.get(m.BackboneCode, (scheme, code)) is None:
            s.add(m.BackboneCode(scheme=scheme, code=code, label=f"{code} label", level=4, parent_code=None, source="s"))
        s.add(ThemeNodeCodeModel(
            code_id=f"c_{node_id}_{code}", taxonomy_id=w.tid, taxonomy_version=1, node_id=node_id, scheme=scheme, code=code,
            match=match, status="approved", source="user", proposed_by="u1", proposed_at=NOW, reviewed_by="u2", reviewed_at=NOW))


# --- company ---------------------------------------------------------------------------------------------------


def test_a_company_gets_its_exposures_with_path_and_codes_and_its_classifications(world):  # AC-43
    w = world
    a = w.company()
    w.run("R", 0)
    w.expose(a, "R", "a1", "include", 0.34)
    w.expose(a, "R", "p1", "exclude", None)
    _approved_code(w, "a1")
    with transaction() as s:
        s.add(m.CompanyClassification(company_id=a, scheme="NACE2.1", code="27.11", share_pct=60, basis="reported", source="t"))
    res = w.post({"company_id": str(a)})
    assert res.status_code == 200
    body = res.json()
    assert (body["kind"], body["company_id"], body["name"]) == ("company", str(a), "Alpha")
    first, second = body["exposures"]
    assert (first["node_id"], first["verdict"], first["share"], first["run_id"]) == ("a1", "include", 0.34, "R")
    assert first["path"] == ["Electrification", "EV manufacturing"] and first["node_name"] == "EV manufacturing"
    assert first["codes"] == [{"scheme": "NACE2.1", "code": "27.11", "label": "27.11 label", "match": "exact"}]
    assert (second["node_id"], second["verdict"], second["share"], second["path"], second["codes"]) == (
        "p1", "exclude", None, ["Electrification", "EV manufacturing", "Inverter"], [])
    assert body["classifications"] == [{"scheme": "NACE2.1", "code": "27.11", "share_pct": 60.0, "basis": "reported"}]
    assert body["node"] is None and body["companies"] is None


def test_a_company_without_rows_has_empty_lists(world):
    a = world.company()
    body = world.post({"company_id": str(a)}).json()
    assert (body["exposures"], body["classifications"]) == ([], [])


def test_a_company_sees_only_the_rows_of_its_newest_run_per_taxonomy(world):  # Decision 4
    w = world
    a = w.company()
    w.run("R", 0)
    w.run("R2", 5)
    w.expose(a, "R", "a1", "include", 0.5)
    w.expose(a, "R2", "p1", "include", 0.2)
    assert [(e["node_id"], e["run_id"]) for e in w.post({"company_id": str(a)}).json()["exposures"]] == [("p1", "R2")]


def test_an_exposure_on_a_proposed_node_keeps_its_name_but_has_no_path(world):
    w = world
    a = w.company()
    w.run("R", 0)
    w.expose(a, "R", "q1", "include", 0.1)
    [e] = w.post({"company_id": str(a)}).json()["exposures"]
    assert (e["node_name"], e["path"]) == ("Charger", [])


# --- node ------------------------------------------------------------------------------------------------------


def test_a_node_lists_codes_approved_neighbours_boms_and_companies(world):  # AC-44, AC-45
    w = world
    a = w.company()
    w.run("R", 0)
    w.expose(a, "R", "a1", "include", 0.34)
    _approved_code(w, "p1", "HS2022", "8501.10", "narrower")
    with transaction() as s:
        s.add(BomModel(bom_id="b1", taxonomy_id=w.tid, taxonomy_version=1, node_id="p1", label="Inverter BoM"))
        s.flush()
        for i, status in enumerate(["approved"] * 3 + ["proposed"]):
            s.add(BomLineModel(line_id=f"l{i}", bom_id="b1", position=i, kind="material", central=1, unit="kg", year=2025,
                               source={}, status=status))
    a1 = w.post(w.node("a1")).json()
    assert a1["kind"] == "node" and a1["node"] == {
        "node_id": "a1", "kind": "BusinessActivity", "name": "EV manufacturing", "definition": "EV manufacturing def",
        "status": "approved"}
    assert [(n["relation"], n["direction"], n["node_id"]) for n in a1["neighbours"]] == [
        ("INCLUDES_ACTIVITY", "in", "th"), ("PRODUCES", "out", "p1")]  # the proposed edge to q1 is not shown
    assert a1["boms"] == [] and a1["codes"] == []
    assert [(c["company_id"], c["name"], c["share"], c["run_id"]) for c in a1["companies"]] == [(str(a), "Alpha", 0.34, "R")]
    p1 = w.post(w.node("p1")).json()
    assert p1["boms"] == [{"bom_id": "b1", "label": "Inverter BoM", "line_count": 3}]
    assert [(n["relation"], n["direction"], n["node_id"]) for n in p1["neighbours"]] == [("PRODUCES", "in", "a1")]
    assert p1["codes"] == [{"scheme": "HS2022", "code": "8501.10", "label": "8501.10 label", "match": "narrower"}]
    assert p1["companies"] == [] and p1["exposures"] is None


def test_a_company_counts_with_its_newest_run_of_the_requested_version(world):  # AC-47c
    w = world
    with transaction() as s:
        _graph(s, w.tid, 2)
    a = w.company()
    w.run("R", 0)
    w.run("R6", 5, version=2)
    w.expose(a, "R", "a1", "include", 0.3)
    w.expose(a, "R6", "a1", "include", 0.6, version=2)
    [c] = w.post(w.node("a1")).json()["companies"]
    assert (c["company_id"], c["run_id"], c["share"]) == (str(a), "R", 0.3)


def test_a_later_run_that_only_excludes_the_node_removes_the_company(world):  # AC-47e
    w = world
    a = w.company()
    w.run("R", 0)
    w.run("R7", 5)
    w.expose(a, "R", "a1", "include", 0.3)
    w.expose(a, "R7", "a1", "exclude", None)
    assert w.post(w.node("a1")).json()["companies"] == []


def test_a_node_lists_the_fifty_highest_shares_highest_first(world):  # AC-48
    w = world
    w.run("R", 0)
    for i in range(60):
        w.expose(w.company(f"C{i:02}"), "R", "a1", "include", round(0.01 + i * 0.01, 2))
    shares = [c["share"] for c in w.post(w.node("a1")).json()["companies"]]
    assert len(shares) == 50 and shares == sorted(shares, reverse=True) and shares[0] == 0.6 and shares[-1] == 0.11


def test_a_restricted_company_is_flagged_not_hidden(world):  # AC-47h
    w = world
    a = w.company(restricted=True)
    w.run("R", 0)
    w.expose(a, "R", "a1", "include", 0.3)
    body = w.post(w.node("a1")).json()
    assert [c["company_id"] for c in body["companies"]] == [str(a)]
    assert body["provenance"]["restricted_issuers"] == [str(a)]
    assert w.post({"company_id": str(a)}).json()["provenance"]["restricted_issuers"] == [str(a)]


# --- refusals --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [
    {"company_id": str(uuid.uuid4()), "node_id": "x"}, {}, {"taxonomy_id": "T", "version": 1},
    {"taxonomy_id": "T", "node_id": "x"}, {"company_id": str(uuid.uuid4()), "taxonomy_id": "T", "version": 1, "node_id": "x"}])
def test_any_other_combination_is_refused_with_the_usage_text(world, body):  # AC-46, AC-46b
    res = world.post(body)
    assert (res.status_code, res.json()["detail"]) == (422, USAGE)


def test_a_company_id_that_is_not_a_uuid_is_refused(world):  # AC-46c
    assert world.post({"company_id": "not-a-uuid"}).status_code == 422


def test_unknown_company_node_and_graph_answer_404(world):  # AC-47, AC-47b, AC-47d, AC-47g
    w = world
    ghost = str(uuid.uuid4())
    assert (w.post({"company_id": ghost}).status_code, w.post({"company_id": ghost}).json()["detail"]) == (404, f"unknown company {ghost}")
    for node_id in ("nope", "q1"):  # unknown, and proposed (approved knowledge only)
        res = w.post(w.node(node_id))
        assert (res.status_code, res.json()["detail"]) == (404, f"unknown node {node_id}")
    for version in (9, 2):  # no such taxonomy version, and a version without a graph
        res = w.post({"taxonomy_id": w.tid, "version": version, "node_id": "a1"})
        assert (res.status_code, res.json()["detail"]) == (404, f"no theme graph for {w.tid} v{version}")


# --- agents ----------------------------------------------------------------------------------------------------


def test_the_sandbox_tool_route_serves_it(world):  # AC-47f
    w = world
    a = w.company()
    w.run("R", 0)
    w.expose(a, "R", "a1", "include", 0.3)
    w.expose(a, "R", "p1", "exclude", None)
    tools = FastAPI()
    tools.include_router(sandbox_tools.router)
    token = sandbox.mint_token(["ontology_context"], PRINCIPAL)
    res = TestClient(tools).post("/api/sandbox/tools/ontology_context", json={"company_id": str(a)},
                                 headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert (res.json()["kind"], len(res.json()["exposures"])) == ("company", 2)
