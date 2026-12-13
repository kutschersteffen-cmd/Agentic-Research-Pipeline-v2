"""ontology-context slice 3: the read `ontology_context` (rows AC-40 to AC-41, AC-43 to AC-48, AC-47b to AC-47h).

Real Postgres; the graph, runs and exposures are inserted straight into their tables, the taxonomy sits on a
file-backed TaxonomyStore that the R&D Lab adapter is pointed at.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.db import models as m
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
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

URL = "/api/semantic/query/ontology-context"
NOW = datetime(2026, 12, 1, tzinfo=UTC)
ITEM = dict(sources=[], proposer={"kind": "user", "id": "u1"}, proposed_at=NOW, methodology_version="v1")
GIVE = "give company_id, or taxonomy_id with version and node_id"


def node(tid, version, node_id, kind, name, status="approved", activity_id=None) -> ThemeGraphNodeModel:
    return ThemeGraphNodeModel(taxonomy_id=tid, taxonomy_version=version, node_id=node_id, kind=kind, name=name,
                               status=status, activity_id=activity_id, **ITEM)


def edge(tid, version, edge_id, relation, src, dst, status="approved") -> ThemeGraphEdgeModel:
    return ThemeGraphEdgeModel(taxonomy_id=tid, taxonomy_version=version, edge_id=edge_id, relation=relation,
                               from_node_id=src, to_node_id=dst, status=status, **ITEM)


def exposure(company_id, run_id, node_id, tid, *, verdict="include", share=None, version=1, **fields):
    return CompanyThemeExposureModel(
        company_id=company_id, run_id=run_id, taxonomy_id=tid, taxonomy_version=version, node_id=node_id,
        activity_id="act_a1", verdict=verdict, exposure_estimate="significant", share=share, **fields)


def add_run(run_id, minutes=0, status=m.RunStatus.COMPLETED) -> m.Run:
    return m.Run(run_id=run_id, run_type="theme", status=status, created_at=NOW + timedelta(minutes=minutes))


@pytest.fixture
def world(pg, tmp_path, monkeypatch):
    """Taxonomy ELEC v1 with an approved graph: theme -> activity a1 -> product p1 (also a proposed edge to p2), a
    proposed node q1, an approved NACE code on a1, a BoM on p1, and company A exposed to a1 (0.34) and excluded from p1."""
    store = TaxonomyStore(tmp_path / "tax")
    act = ActivityDefinition(activity_id="act_a1", name="Motors", in_scope_description="Making motors.",
                             out_of_scope_description="None.")
    tid = store.create("Elec", ThemeDefinition(name="Elec", description="d", activities=[act]),
                       DerivationMethod.MANUAL).taxonomy_id
    monkeypatch.setattr("arp.domains.rd_lab.semantic.TaxonomyStore", lambda *_a, **_k: store)
    a = uuid.uuid4()
    with transaction() as s:
        s.add(ThemeGraphModel(taxonomy_id=tid, taxonomy_version=1, created_by="t"))
        s.flush()
        s.add_all([node(tid, 1, "th", "Theme", "Electrification"), node(tid, 1, "a1", "BusinessActivity", "Motors", activity_id="act_a1"),
                   node(tid, 1, "p1", "ProductTechnology", "Inverter"), node(tid, 1, "p2", "ProductTechnology", "Cable"),
                   node(tid, 1, "q1", "ProductTechnology", "Draft", status="proposed")])
        s.flush()
        s.add_all([edge(tid, 1, "e1", "INCLUDES_ACTIVITY", "th", "a1"), edge(tid, 1, "e2", "PRODUCES", "a1", "p1"),
                   edge(tid, 1, "e3", "PRODUCES", "a1", "p2", status="proposed")])
        s.add_all([
            m.BackboneCode(scheme="NACE2.1", code="27.11", label="Electric motors", level=4, parent_code=None, source="s"),
            m.Company(id=a, name="Alpha"), add_run("R"),
            m.CompanyClassification(company_id=a, scheme="NACE2.1", code="27.11", share_pct=60, basis="reported", source="s")])
        s.flush()
        s.add_all([
            ThemeNodeCodeModel(code_id="tgc_1", taxonomy_id=tid, taxonomy_version=1, node_id="a1", scheme="NACE2.1", code="27.11",
                               match="exact", status="approved", source="user", proposed_by="u1", proposed_at=NOW,
                               reviewed_by="u2", reviewed_at=NOW),
            ThemeNodeCodeModel(code_id="tgc_2", taxonomy_id=tid, taxonomy_version=1, node_id="a1", scheme="NACE2.1", code="99.99",
                               match="exact", status="proposed", source="user", proposed_by="u1", proposed_at=NOW),
            BomModel(bom_id="bom_1", taxonomy_id=tid, taxonomy_version=1, node_id="p1", label="Inverter BoM"),
            exposure(a, "R", "a1", tid, share=0.34, basis="reported"),
            exposure(a, "R", "p1", tid, verdict="exclude"),
        ])
        s.flush()
        s.add_all([BomLineModel(line_id=f"l{i}", bom_id="bom_1", position=i, kind="material", central=1, unit="kg", year=2025,
                                source={}, status=status) for i, status in enumerate(["approved"] * 3 + ["proposed"])])
    return type("World", (), {"tid": tid, "a": a, "client": TestClient(app), "store": store})


def ask(w, **body):
    return w.client.post(URL, json=body)


def test_a_company_gets_its_exposures_with_path_codes_and_classifications(world):  # AC-43
    body = ask(world, company_id=str(world.a)).json()
    assert (body["kind"], body["company_id"], body["name"]) == ("company", str(world.a), "Alpha")
    a1, p1 = body["exposures"]  # share order: 0.34, then none
    assert (a1["verdict"], a1["share"], a1["basis"], a1["path"]) == ("include", 0.34, "reported", ["Electrification", "Motors"])
    assert a1["codes"] == [{"scheme": "NACE2.1", "code": "27.11", "label": "Electric motors", "match": "exact"}]
    assert (p1["verdict"], p1["path"], p1["codes"]) == ("exclude", ["Electrification", "Motors", "Inverter"], [])
    assert body["classifications"] == [{"scheme": "NACE2.1", "code": "27.11", "share_pct": 60.0, "basis": "reported"}]


def test_a_node_gets_codes_neighbours_boms_and_companies(world):  # AC-44, AC-45
    body = ask(world, taxonomy_id=world.tid, version=1, node_id="a1").json()
    assert body["node"] == {"node_id": "a1", "kind": "BusinessActivity", "name": "Motors", "definition": "", "status": "approved"}
    assert [c["code"] for c in body["codes"]] == ["27.11"]
    assert [(n["relation"], n["direction"], n["node_id"]) for n in body["neighbours"]] == [
        ("INCLUDES_ACTIVITY", "in", "th"), ("PRODUCES", "out", "p1")]
    assert body["boms"] == []
    assert [(c["name"], c["share"], c["run_id"]) for c in body["companies"]] == [("Alpha", 0.34, "R")]
    p1 = ask(world, taxonomy_id=world.tid, version=1, node_id="p1").json()
    assert p1["boms"] == [{"bom_id": "bom_1", "label": "Inverter BoM", "line_count": 3}]
    assert ("PRODUCES", "in", "a1") in [(n["relation"], n["direction"], n["node_id"]) for n in p1["neighbours"]]
    assert p1["companies"] == []  # A's only row on p1 is an exclude


@pytest.mark.parametrize("body", [{"company_id": str(uuid.uuid4()), "node_id": "x"}, {}, {"taxonomy_id": "T", "version": 1}])
def test_a_request_with_the_wrong_fields_answers_422(world, body):  # AC-46, AC-46b
    res = ask(world, **body)
    assert (res.status_code, res.json()["detail"]) == (422, GIVE)


def test_a_company_id_that_is_not_a_uuid_answers_422(world):  # AC-46c
    assert ask(world, company_id="not-a-uuid").status_code == 422


def test_unknown_company_node_and_graph_answer_404(world):
    who = str(uuid.uuid4())
    assert (ask(world, company_id=who).status_code, ask(world, company_id=who).json()["detail"]) == (404, f"unknown company {who}")  # AC-47
    for node_id in ("nope", "q1"):  # AC-47b, AC-47d: unknown, proposed
        res = ask(world, taxonomy_id=world.tid, version=1, node_id=node_id)
        assert (res.status_code, res.json()["detail"]) == (404, f"unknown node {node_id}")
    res = ask(world, taxonomy_id=world.tid, version=9, node_id="a1")  # AC-47g
    assert (res.status_code, res.json()["detail"]) == (404, f"no theme graph for {world.tid} v9")


def test_the_newest_run_of_the_version_decides_who_is_exposed(world):  # AC-47c, AC-47e
    tid = world.tid
    world.store.new_version(tid, world.store.get(tid, 1).theme, None)
    with transaction() as s:
        s.add_all([ThemeGraphModel(taxonomy_id=tid, taxonomy_version=2, created_by="t")])
        s.flush()
        s.add_all([node(tid, 2, "a1", "BusinessActivity", "Motors", activity_id="act_a1"), add_run("R6", 10), add_run("R7", 20)])
        s.flush()
        s.add(exposure(world.a, "R6", "a1", tid, version=2, share=0.5))
        s.add(exposure(world.a, "R7", "a1", tid, verdict="exclude"))
    companies = ask(world, taxonomy_id=tid, version=1, node_id="a1").json()["companies"]
    assert companies == []  # R7 (v1, later) only excludes a1: the v1 answer ignores R6, which is on v2
    assert [c["run_id"] for c in ask(world, taxonomy_id=tid, version=2, node_id="a1").json()["companies"]] == ["R6"]


def test_a_run_that_is_running_again_is_passed_over(world):
    with transaction() as s:
        s.get(m.Run, "R").status = m.RunStatus.RUNNING
    assert ask(world, taxonomy_id=world.tid, version=1, node_id="a1").json()["companies"] == []
    assert ask(world, company_id=str(world.a)).json()["exposures"] == []


def test_a_node_lists_the_fifty_highest_shares(world):  # AC-48
    with transaction() as s:
        companies = [m.Company(name=f"C{i:02d}") for i in range(60)]
        s.add_all(companies)
        s.flush()
        s.add_all(exposure(c.id, "R", "a1", world.tid, share=(i + 1) / 100) for i, c in enumerate(companies))
    shares = [c["share"] for c in ask(world, taxonomy_id=world.tid, version=1, node_id="a1").json()["companies"]]
    assert shares == sorted([x / 100 for x in range(1, 61)] + [0.34], reverse=True)[:50]  # plus Alpha's 0.34


def test_restricted_companies_are_flagged_not_hidden(world):  # AC-47h
    with transaction() as s:
        s.get(m.Company, world.a).is_restricted = True
    node_body = ask(world, taxonomy_id=world.tid, version=1, node_id="a1").json()
    assert len(node_body["companies"]) == 1 and node_body["provenance"]["restricted_issuers"] == [str(world.a)]
    assert ask(world, company_id=str(world.a)).json()["provenance"]["restricted_issuers"] == [str(world.a)]


def test_the_sandbox_serves_it_to_a_token(world):  # AC-47f
    from arp.agent import sandbox
    from arp.core.auth import Principal

    who = Principal(user_id="v1", name="v1", role="viewer")
    token = sandbox.mint_token(["ontology_context"], who)
    res = world.client.post("/api/sandbox/tools/ontology_context", json={"company_id": str(world.a)},
                            headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200 and (res.json()["kind"], len(res.json()["exposures"])) == ("company", 2)


def test_the_capability_is_a_platform_sandbox_read():  # AC-41
    cap = next(c for c in TestClient(app).get("/api/capabilities").json() if c["id"] == "ontology_context")
    assert (cap["lane"], cap["effect"], cap["domain"]) == ("sandbox", "read", "platform")


def test_a_rejected_node_shows_no_codes(world):  # Decision 9: approved knowledge only
    with transaction() as s:
        s.get(ThemeGraphNodeModel, (world.tid, 1, "a1")).status = "rejected"
    a1 = next(e for e in ask(world, company_id=str(world.a)).json()["exposures"] if e["node_id"] == "a1")
    assert (a1["verdict"], a1["path"], a1["codes"]) == ("include", [], [])
