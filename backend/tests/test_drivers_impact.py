"""theme-drivers slice 2: what a driver reaches and who is exposed (rows AC-20 to AC-29, AC-48).

Real Postgres; drivers, links, the graph, runs and exposures go straight into their tables. The impact read needs no
entry in the taxonomy store.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from arp.agent import sandbox
from arp.api.main import app
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.postgres_models import (
    CompanyThemeExposureModel,
    DriverLinkModel,
    DriverModel,
    ThemeGraphEdgeModel,
    ThemeGraphModel,
    ThemeGraphNodeModel,
    ThemeNodeCodeModel,
)
from arp.db.session import transaction

NOW = datetime(2026, 12, 1, tzinfo=UTC)
ITEM = {"sources": [], "proposer": {"kind": "user", "id": "u"}, "proposed_at": NOW, "methodology_version": "v1"}
S = {"url": "https://eur-lex.europa.eu/x", "quote": "q", "location": "Art. 1"}
NODES = (("th", "Theme"), ("a1", "BusinessActivity"), ("a2", "BusinessActivity"), ("p1", "ProductTechnology"),
         ("m1", "InputMaterial"))
EDGES = (("INCLUDES_ACTIVITY", "th", "a1"), ("PRODUCES", "a1", "p1"), ("INPUT_TO", "m1", "p1"), ("PRODUCES", "a2", "m1"))


def graph_rows(tid: str, version: int = 1):
    nodes = [ThemeGraphNodeModel(taxonomy_id=tid, taxonomy_version=version, node_id=n, kind=k, name=n.upper(),
                                 status="approved", **ITEM) for n, k in NODES]
    edges = [ThemeGraphEdgeModel(taxonomy_id=tid, taxonomy_version=version, edge_id=f"e{i}", relation=r, from_node_id=a,
                                 to_node_id=b, status="approved", **ITEM) for i, (r, a, b) in enumerate(EDGES)]
    return nodes, edges


def add_driver(key: str = "cbam", title: str = "CBAM") -> str:
    with transaction() as s:
        s.add(DriverModel(driver_id=f"drv_{key}", kind="regulation", title=title, summary="", jurisdiction="EU",
                          stage="in_effect", source=S, keywords=[], created_by="u1", created_at=NOW))
    return f"drv_{key}"


def add_link(driver_id: str, link_id: str, tid: str | None, node_id: str | None = None, *, direction="positive",
             mechanism="demand", band="strong", status="approved", scheme=None, code=None, version=1) -> None:
    node = {"target": "node", "taxonomy_id": tid, "taxonomy_version": version, "node_id": node_id}
    with transaction() as s:
        s.add(DriverLinkModel(
            link_id=link_id, driver_id=driver_id, direction=direction, mechanism=mechanism, band=band, rationale="r",
            evidence=S, status=status, proposed_by="u1", proposed_at=NOW,
            **(node if node_id else {"target": "code", "scheme": scheme, "code": code}),
            **({"reviewed_by": "u2", "reviewed_at": NOW} if status == "approved" else {})))


def exposure(company_id, node_id, tid, *, run_id="R", verdict="include", share=None, version=1) -> CompanyThemeExposureModel:
    return CompanyThemeExposureModel(
        company_id=company_id, run_id=run_id, taxonomy_id=tid, taxonomy_version=version, node_id=node_id,
        activity_id="act", verdict=verdict, exposure_estimate="significant", share=share)


@pytest.fixture
def world(pg):
    """T v1 with the spec's graph (plus Application ap1 -> theme), companies A (0.4 on a1) and B (none on a2), run R."""
    tid = "T"
    a, b = uuid.uuid4(), uuid.uuid4()
    nodes, edges = graph_rows(tid)
    with transaction() as s:
        s.add(ThemeGraphModel(taxonomy_id=tid, taxonomy_version=1, created_by="t"))
        s.flush()
        s.add_all(nodes)
        s.flush()
        s.add_all(edges)
        s.add_all([m.Company(id=a, name="Alpha"), m.Company(id=b, name="Beta"),
                   m.Run(run_id="R", run_type="theme", status=m.RunStatus.COMPLETED, created_at=NOW)])
        s.flush()
        s.add_all([exposure(a, "a1", tid, share=0.4), exposure(b, "a2", tid)])
    return type("W", (), {"tid": tid, "a": a, "b": b, "client": TestClient(app)})


def impact(w, driver_id="drv_cbam"):
    return w.client.get(f"/api/drivers/{driver_id}/impact")


def shape(body) -> list[tuple]:
    return [(n["node_id"], n["step"], n["via"], n["band"]) for n in body["nodes"]]


@pytest.mark.parametrize(("node", "mechanism", "band", "direction", "expected"), [
    # AC-20: demand walks upstream, the band drops a level per step
    ("p1", "demand", "strong", "positive", [("p1", 0, "node", "strong"), ("a1", 1, "flow", "medium"),
                                           ("m1", 1, "flow", "medium"), ("a2", 2, "flow", "weak")]),
    # AC-21, AC-22, AC-22b: cost walks downstream
    ("m1", "cost", "strong", "negative", [("m1", 0, "node", "strong"), ("p1", 1, "flow", "medium")]),
    ("m1", "cost", "medium", "negative", [("m1", 0, "node", "medium"), ("p1", 1, "flow", "weak")]),
    ("m1", "cost", "weak", "negative", [("m1", 0, "node", "weak")]),
    ("p1", "competition", "strong", "positive", [("p1", 0, "node", "strong")]),  # AC-22c
    ("p1", "subsidy", "weak", "positive", [("p1", 0, "node", "weak")]),
])
def test_the_walk_follows_mechanism_and_band(world, node, mechanism, band, direction, expected):
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, node, mechanism=mechanism, band=band, direction=direction)
    body = impact(world).json()
    assert shape(body) == expected
    assert {n["direction"] for n in body["nodes"]} == {direction}


def test_a_theme_is_left_out_and_not_walked_past(world):  # AC-22d
    with transaction() as s:
        s.add(ThemeGraphNodeModel(taxonomy_id=world.tid, taxonomy_version=1, node_id="ap1", kind="Application",
                                  name="AP1", status="approved", **ITEM))
        s.flush()
        s.add_all([ThemeGraphEdgeModel(taxonomy_id=world.tid, taxonomy_version=1, edge_id=f"x{i}", relation=r,
                                       from_node_id=a, to_node_id=b, status="approved", **ITEM)
                   for i, (r, a, b) in enumerate((("USED_IN", "p1", "ap1"), ("CONTRIBUTES_TO", "ap1", "th")))])
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1", direction="negative", mechanism="cost")
    assert shape(impact(world).json()) == [("p1", 0, "node", "strong"), ("ap1", 1, "flow", "medium")]


def test_one_entry_per_node_and_direction(world):  # AC-23, AC-23b
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    add_link("drv_cbam", "drl_2", world.tid, "a1", band="medium")
    assert [(n["node_id"], n["step"], n["via"], n["band"]) for n in impact(world).json()["nodes"] if n["node_id"] == "a1"] == [
        ("a1", 0, "node", "medium")]
    add_link("drv_cbam", "drl_3", world.tid, "m1", direction="negative", mechanism="cost", band="weak")
    both = [(n["direction"], n["step"], n["band"]) for n in impact(world).json()["nodes"] if n["node_id"] == "m1"]
    assert sorted(both) == [("negative", 0, "weak"), ("positive", 1, "medium")]


def test_companies_are_reached_through_include_exposures(world):  # AC-24, AC-24b
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    body = impact(world).json()
    assert body["companies_more"] == 0
    (a, b) = body["companies"]
    assert (a["name"], b["name"]) == ("Alpha", "Beta")
    hit = a["hits"][0]
    assert (hit["source"], hit["node_id"], hit["band"], hit["step"], hit["share"], hit["run_id"]) == (
        "exposure", "a1", "medium", 1, 0.4, "R")
    assert (b["hits"][0]["node_id"], b["hits"][0]["band"], b["hits"][0]["step"], b["hits"][0]["share"]) == ("a2", "weak", 2, None)
    with transaction() as s:
        s.query(CompanyThemeExposureModel).filter_by(company_id=world.b).update({"verdict": "exclude"})
    assert [c["name"] for c in impact(world).json()["companies"]] == ["Alpha"]


def test_a_code_link_reaches_nodes_on_every_version_and_companies_by_classification(world):  # AC-25, AC-25b
    add_driver()
    add_link("drv_cbam", "drl_1", None, direction="negative", mechanism="cost", band="medium", scheme="HS2022", code="7208.10")
    c = uuid.uuid4()
    nodes, edges = graph_rows(world.tid, 2)
    with transaction() as s:
        s.add(m.Company(id=c, name="Cee"))
        s.add(ThemeGraphModel(taxonomy_id=world.tid, taxonomy_version=2, created_by="t"))
        s.flush()
        s.add_all(nodes)
        s.flush()
        s.add_all(edges)
        s.flush()
        s.add_all([m.CompanyClassification(company_id=c, scheme="HS2022", code="7208.10", share_pct=30, basis="reported", source="s"),
                   *(ThemeNodeCodeModel(code_id=f"tgc_{v}", taxonomy_id=world.tid, taxonomy_version=v, node_id="m1",
                                        scheme="HS2022", code="7208.10", match="exact", status="approved", source="user",
                                        proposed_by="u1", proposed_at=NOW, reviewed_by="u2", reviewed_at=NOW) for v in (1, 2))])
    nodes = impact(world).json()["nodes"]
    assert [(n["taxonomy_version"], n["node_id"], n["step"], n["via"], n["band"]) for n in nodes] == [
        (1, "m1", 0, "code", "medium"), (2, "m1", 0, "code", "medium"), (1, "p1", 1, "flow", "weak"), (2, "p1", 1, "flow", "weak")]
    (company,) = [x for x in impact(world).json()["companies"] if x["name"] == "Cee"]
    (hit,) = company["hits"]
    assert (hit["source"], hit["scheme"], hit["code"], hit["share"], hit["step"], hit["node_id"], hit["run_id"]) == (
        "classification", "HS2022", "7208.10", 0.3, 0, None, None)


def test_only_approved_links_and_approved_graph_items_count(world):  # AC-26, AC-26b, AC-26c
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1", status="proposed")
    assert impact(world).json() == {"driver_id": "drv_cbam", "nodes": [], "companies": [], "companies_more": 0}
    add_link("drv_cbam", "drl_2", world.tid, "m1", direction="negative", mechanism="cost")
    with transaction() as s:
        s.get(ThemeGraphNodeModel, (world.tid, 1, "m1")).status = "rejected"
    assert impact(world).json()["nodes"] == []
    assert impact(world, "drv_nope").json() == {"detail": "unknown driver"}


def test_a_link_stays_on_its_version(world):  # AC-26c
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    nodes, edges = graph_rows(world.tid, 2)
    with transaction() as s:
        s.add(ThemeGraphModel(taxonomy_id=world.tid, taxonomy_version=2, created_by="t"))
        s.flush()
        s.add_all(nodes)
        s.flush()
        s.add_all(edges)
    assert {n["taxonomy_version"] for n in impact(world).json()["nodes"]} == {1}


def test_a_company_reads_its_drivers_best_first(world):  # AC-27, AC-27b, AC-27c, AC-27d
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    add_driver("aaa", "AAA")
    add_link("drv_aaa", "drl_2", world.tid, "a1", band="weak")
    out = world.client.get(f"/api/companies/{world.a}/drivers").json()
    assert out["company_id"] == str(world.a)
    assert [(d["driver_id"], d["hits"][0]["node_id"], d["hits"][0]["band"]) for d in out["drivers"]] == [
        ("drv_cbam", "a1", "medium"), ("drv_aaa", "a1", "weak")]
    nobody = str(uuid.uuid4())
    with transaction() as s:
        s.add(m.Company(id=uuid.UUID(nobody), name="Lonely"))
    assert world.client.get(f"/api/companies/{nobody}/drivers").json()["drivers"] == []
    res = world.client.get("/api/companies/nope/drivers")
    assert (res.status_code, res.json()["detail"]) == (404, "Company not found")


def test_companies_are_capped_at_200(world):  # AC-29
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "a1", band="weak")
    with transaction() as s:
        s.query(CompanyThemeExposureModel).delete()
        people = [m.Company(name=f"C{i:03d}") for i in range(210)]
        s.add_all(people)
        s.flush()
        s.add_all(exposure(c.id, "a1", world.tid) for c in people)
    body = impact(world).json()
    assert (len(body["companies"]), body["companies_more"]) == (200, 10)


URL = "/api/semantic/query/driver-impact"


def test_the_semantic_route_answers_by_driver_and_by_company(world):  # AC-28, AC-28b, AC-28e, AC-28f
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    by_driver = world.client.post(URL, json={"driver_id": "drv_cbam"}).json()
    plain = impact(world).json()
    assert (by_driver["nodes"], by_driver["companies"]) == (plain["nodes"], plain["companies"])
    assert by_driver["provenance"]["restricted_issuers"] == []
    by_company = world.client.post(URL, json={"company_id": str(world.a)}).json()
    assert by_company["drivers"] == world.client.get(f"/api/companies/{world.a}/drivers").json()["drivers"]
    res = world.client.post(URL, json={})
    assert (res.status_code, res.json()["detail"]) == (422, "give driver_id or company_id")
    res = world.client.post(URL, json={"driver_id": "drv_cbam", "company_id": str(world.a)})
    assert (res.status_code, res.json()["detail"]) == (422, "give driver_id or company_id")
    zero = "00000000-0000-0000-0000-000000000000"
    res = world.client.post(URL, json={"company_id": zero})
    assert (res.status_code, res.json()["detail"]) == (404, f"unknown company {zero}")
    res = world.client.post(URL, json={"driver_id": "drv_nope"})
    assert (res.status_code, res.json()["detail"]) == (404, "unknown driver")


def test_restricted_companies_are_flagged_not_hidden(world):  # AC-28d
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    with transaction() as s:
        s.get(m.Company, world.a).is_restricted = True
    body = world.client.post(URL, json={"driver_id": "drv_cbam"}).json()
    assert body["provenance"]["restricted_issuers"] == [str(world.a)]
    assert str(world.a) in {c["company_id"] for c in body["companies"]}


def test_the_sandbox_serves_it_and_the_catalog_lists_it(world):  # AC-28c, AC-28g
    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    token = sandbox.mint_token(["driver_impact"], Principal(user_id="v1", name="v1", role="viewer"))
    res = world.client.post("/api/sandbox/tools/driver_impact", json={"driver_id": "drv_cbam"},
                            headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200 and res.json()["nodes"] == impact(world).json()["nodes"]
    caps = world.client.get("/api/capabilities").json()
    cap = next(c for c in caps if c["id"] == "driver_impact")
    assert (cap["lane"], cap["effect"], cap["domain"]) == ("sandbox", "read", "platform")
    assert sum(c["lane"] == "sandbox" for c in caps) == 19


def test_no_skill_lists_it_and_traverse_relations_is_unchanged(world):  # AC-48
    assert "driver_impact" not in world.client.get("/api/agent/skills").text
    traverse = next(c for c in world.client.get("/api/capabilities").json() if c["id"] == "traverse_relations")
    assert "(SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO)" in str(traverse)


def test_a_companys_drivers_read_only_its_own_rows_and_the_ledger_shows_them(world, monkeypatch):  # AC-27, AC-35
    from arp.domains.rd_lab import drivers_impact

    add_driver()
    add_link("drv_cbam", "drl_1", world.tid, "p1")
    asked: list = []
    real = drivers_impact.node_exposures
    monkeypatch.setattr(drivers_impact, "node_exposures", lambda *a: (asked.append(a[4:]), real(*a))[1])
    out = world.client.get(f"/api/companies/{world.a}/drivers").json()
    assert asked and all(extra == (world.a,) for extra in asked)
    assert [d["driver_id"] for d in out["drivers"]] == ["drv_cbam"]
    ledger = world.client.get(f"/api/companies/{world.a}/ledger?tab=activities").json()["content"]
    assert ledger["drivers"] == out["drivers"]
    assert world.client.get(f"/api/companies/{world.a}/ledger?tab=profile").json()["content"].get("drivers") is None
