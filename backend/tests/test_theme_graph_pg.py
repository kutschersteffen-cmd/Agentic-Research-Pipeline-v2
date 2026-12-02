"""theme-knowledge-graph slice 2: `init`, read, propose a node, propose an edge (rows AC-6 to AC-15, AC-38 to AC-40, AC-50).

Real Postgres through the app's router, with the taxonomy fixture ELEC from the spec on a file-backed TaxonomyStore.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import current_user
from arp.api.main import app
from arp.db.postgres_models import ThemeGraphNodeModel
from arp.db.session import transaction
from arp.schemas.authority_taxonomy import SectorCode
from arp.schemas.common import Citation, DocType
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from tests.conftest import PRINCIPAL

QUOTE = "EV manufacturing is the assembly of battery electric vehicles."
SCOPE = ("Assembly of battery electric passenger cars and vans, including the drivetrain integration, final assembly "
         "lines and the vehicle testing done before delivery.")
BODY = {"methodology_version": "sag-v1", "proposer": {"kind": "model", "id": "m1"}, "sources": [{"title": "t", "quote": "q"}]}


@pytest.fixture
def elec(pg, tmp_path):
    """ELEC: taxonomy v1 (draft) with a human-approved activity `act_ev` and an unapproved `act_cell`."""
    store = TaxonomyStore(tmp_path / "tax")
    ev = ActivityDefinition(
        activity_id="act_ev", name="EV manufacturing", in_scope_description=SCOPE,
        out_of_scope_description="Making combustion engine vehicles.", human_approved=True,
        source_citation=Citation(doc_id="doc_iea", doc_type=DocType.RESEARCH_PAPER, quote=QUOTE, page=12),
        sector_codes=[SectorCode(system="NACE", code="29.10", origin="source")])
    cell = ActivityDefinition(
        activity_id="act_cell", name="Battery cell manufacturing", in_scope_description="Making lithium-ion cells.",
        out_of_scope_description="Pack assembly.")
    theme = ThemeDefinition(name="Electrification", description="Shift of energy use to electricity.", activities=[ev, cell])
    taxonomy = store.create("Electrification", theme, DerivationMethod.MANUAL)
    app.dependency_overrides.update({deps.get_taxonomy_store: lambda: store, current_user: lambda: PRINCIPAL})
    yield taxonomy.taxonomy_id
    app.dependency_overrides.clear()


@pytest.fixture
def client(elec):
    return TestClient(app)


def _base(elec: str, version: int = 1) -> str:
    return f"/api/theme-graph/{elec}/{version}"


def _node(client, elec, **fields):
    return client.post(f"{_base(elec)}/nodes", json={"kind": "ProductTechnology", "name": "Inverter", **BODY, **fields})


def _edge(client, elec, **fields):
    body = {"relation": "USES_TECHNOLOGY", **BODY, **fields}
    return client.post(f"{_base(elec)}/edges", json=body)


@pytest.fixture
def graph(client, elec):
    """After `init`: the nodes by name and the products `Inverter` (proposed)."""
    assert client.post(f"{_base(elec)}/init").status_code == 201
    nodes = {n["name"]: n for n in client.get(_base(elec)).json()["nodes"]}
    nodes["Inverter"] = _node(client, elec).json()
    return nodes


def test_init_creates_the_theme_and_one_node_per_activity(client, elec):
    res = client.post(f"{_base(elec)}/init")
    assert res.status_code == 201
    body = res.json()
    assert len(body["created_nodes"]) == 3 and body["removed_nodes"] == [] and body["copied_from_version"] is None

    graph = client.get(_base(elec)).json()
    by_name = {n["name"]: n for n in graph["nodes"]}
    theme, ev, cell = by_name["Electrification"], by_name["EV manufacturing"], by_name["Battery cell manufacturing"]
    assert theme["kind"] == "Theme" and theme["status"] == "approved"
    assert [s["quote"] for s in theme["sources"]] == ["Shift of energy use to electricity."]
    assert ev["activity_id"] == "act_ev" and ev["status"] == "approved"
    assert ev["industry_codes"] == [{"scheme": "NACE", "code": "29.10"}]
    assert [s["quote"] for s in ev["sources"]] == [QUOTE]
    assert cell["status"] == "proposed" and cell["sources"] == []
    edges = {e["to_node_id"]: e for e in graph["edges"]}
    assert len(graph["edges"]) == 2 and {e["relation"] for e in graph["edges"]} == {"INCLUDES_ACTIVITY"}
    assert {e["from_node_id"] for e in graph["edges"]} == {theme["node_id"]}
    assert edges[ev["node_id"]]["status"] == "approved" and edges[cell["node_id"]]["status"] == "proposed"


def test_init_twice_and_for_an_unknown_version_are_refused(client, elec):
    client.post(f"{_base(elec)}/init")
    again = client.post(f"{_base(elec)}/init")
    assert (again.status_code, again.json()["detail"]) == (409, "graph exists")
    unknown = client.post(f"{_base(elec, 9)}/init")
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "unknown taxonomy version")


def test_a_proposed_node_is_stored_as_proposed(client, elec):
    client.post(f"{_base(elec)}/init")
    res = _node(client, elec)
    assert res.status_code == 201
    assert res.json()["node_id"].startswith("tgn_") and res.json()["status"] == "proposed"


def test_a_caller_cannot_set_status_or_relevance(client, elec):
    client.post(f"{_base(elec)}/init")
    assert _node(client, elec, status="approved").status_code == 422
    assert len(client.get(_base(elec)).json()["nodes"]) == 3


def test_an_activity_node_needs_a_real_free_activity_id(client, elec):
    client.post(f"{_base(elec)}/init")
    unknown = _node(client, elec, kind="BusinessActivity", activity_id="act_nope")
    assert unknown.status_code == 422
    taken = _node(client, elec, kind="BusinessActivity", activity_id="act_ev")
    assert (taken.status_code, taken.json()["detail"]) == (422, "activity node exists")
    on_a_product = _node(client, elec, activity_id="act_ev")
    assert on_a_product.status_code == 422


def test_a_second_theme_node_is_refused(client, elec):
    client.post(f"{_base(elec)}/init")
    res = _node(client, elec, kind="Theme", name="Again")
    assert (res.status_code, res.json()["detail"]) == (422, "graph has a theme node")


def test_an_edge_between_kinds_the_relation_does_not_connect_is_refused(client, graph, elec):
    res = _edge(client, elec, relation="COMPONENT_OF", from_node_id=graph["EV manufacturing"]["node_id"],
                to_node_id=graph["Inverter"]["node_id"])
    assert (res.status_code, res.json()["detail"]) == (422, "COMPONENT_OF does not allow BusinessActivity -> ProductTechnology")


def test_an_edge_with_a_relation_outside_the_vocabulary_is_refused(client, graph, elec):
    ends = {"from_node_id": graph["EV manufacturing"]["node_id"], "to_node_id": graph["Inverter"]["node_id"]}
    for relation in ("SELLS_TO", "SUPPLIES_TO"):  # not a relation at all; a relation of another store
        res = _edge(client, elec, relation=relation, **ends)
        assert (res.status_code, res.json()["detail"]) == (422, "unknown relation")


def test_a_relation_that_is_not_in_v1_is_refused(client, graph, elec):
    res = _edge(client, elec, relation="DEPENDS_ON", from_node_id=graph["EV manufacturing"]["node_id"],
                to_node_id=graph["Battery cell manufacturing"]["node_id"])
    assert (res.status_code, res.json()["detail"]) == (422, "relation DEPENDS_ON is not in V1")


def test_an_edge_refuses_a_numeric_relevance_and_a_backwards_window(client, graph, elec):
    ends = {"from_node_id": graph["EV manufacturing"]["node_id"], "to_node_id": graph["Inverter"]["node_id"]}
    assert _edge(client, elec, relevance=0.4, **ends).status_code == 422
    backwards = _edge(client, elec, effective_from="2026-06-01", effective_to="2026-01-01", **ends)
    assert backwards.status_code == 422
    assert len(client.get(_base(elec)).json()["edges"]) == 2


def test_an_edge_needs_two_different_existing_nodes(client, graph, elec):
    inverter = graph["Inverter"]["node_id"]
    unknown = _edge(client, elec, from_node_id="tgn_nope", to_node_id=inverter)
    assert (unknown.status_code, unknown.json()["detail"]) == (422, "unknown node")
    loop = _edge(client, elec, relation="COMPONENT_OF", from_node_id=inverter, to_node_id=inverter)
    assert (loop.status_code, loop.json()["detail"]) == (422, "self loop")


def test_a_proposed_edge_is_stored_once(client, graph, elec):
    ends = {"from_node_id": graph["EV manufacturing"]["node_id"], "to_node_id": graph["Inverter"]["node_id"]}
    first = _edge(client, elec, **ends)
    assert first.status_code == 201
    assert first.json()["edge_id"].startswith("tge_") and first.json()["status"] == "proposed"
    again = _edge(client, elec, **ends)
    assert (again.status_code, again.json()["detail"]) == (409, "edge exists")


def test_every_call_but_init_needs_a_graph(client, elec):
    for res in (client.get(_base(elec)), _node(client, elec),
                _edge(client, elec, from_node_id="tgn_a", to_node_id="tgn_b")):
        assert (res.status_code, res.json()["detail"]) == (404, "no graph")


def test_init_accepts_taxonomy_and_activity_names_longer_than_a_proposal_may_have(client, elec, tmp_path):
    store = TaxonomyStore(tmp_path / "long")
    act = ActivityDefinition(activity_id="act_long", name="A" * 300, in_scope_description=SCOPE, out_of_scope_description="y")
    tax = store.create("T" * 300, ThemeDefinition(name="T" * 300, description="d", activities=[act]), DerivationMethod.MANUAL)
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: store
    assert client.post(_base(tax.taxonomy_id) + "/init").status_code == 201


def test_the_database_refuses_two_live_nodes_for_one_activity(client, elec):
    from sqlalchemy.exc import IntegrityError

    client.post(f"{_base(elec)}/init")
    [ev] = [n for n in client.get(_base(elec)).json()["nodes"] if n["activity_id"] == "act_ev"]
    with pytest.raises(IntegrityError), transaction() as session:
        session.add(ThemeGraphNodeModel(
            taxonomy_id=elec, taxonomy_version=1, node_id="tgn_dup", kind="BusinessActivity", name="dup",
            activity_id="act_ev", sources=[], status="proposed", proposer={"kind": "user", "id": "x"},
            proposed_at=ev["proposed_at"], methodology_version="m"))


def test_a_node_keeps_its_external_ids_and_cpa_code(client, elec):
    client.post(f"{_base(elec)}/init")
    res = _node(client, elec, external_ids=[{"scheme": "wikidata", "id": "Q12345"}, {"scheme": "eurovoc", "id": "4146"}],
                industry_codes=[{"scheme": "CPA", "code": "27.11"}])
    assert res.status_code == 201
    [node] = [n for n in client.get(_base(elec)).json()["nodes"] if n["name"] == "Inverter"]
    assert node["external_ids"] == [{"scheme": "wikidata", "id": "Q12345"}, {"scheme": "eurovoc", "id": "4146"}]
    assert node["industry_codes"] == [{"scheme": "CPA", "code": "27.11"}]


@pytest.mark.parametrize("external_id", [
    {"scheme": "wikidata", "id": "lithium"}, {"scheme": "wikidata", "id": "Q0"}, {"scheme": "wikidata", "id": "Q12\n"},
    {"scheme": "eurovoc", "id": "  "}, {"scheme": "dbpedia", "id": "x"}])
def test_a_bad_external_id_is_refused(client, elec, external_id):
    client.post(f"{_base(elec)}/init")
    assert _node(client, elec, external_ids=[external_id]).status_code == 422
    assert len(client.get(_base(elec)).json()["nodes"]) == 3


def test_the_same_external_id_twice_is_refused_but_two_of_one_scheme_are_fine(client, elec):
    client.post(f"{_base(elec)}/init")
    twice = _node(client, elec, external_ids=[{"scheme": "wikidata", "id": "Q1"}, {"scheme": "wikidata", "id": "Q1"}])
    assert (twice.status_code, twice.json()["detail"]) == (422, "duplicate external id")
    two = _node(client, elec, external_ids=[{"scheme": "wikidata", "id": "Q1"}, {"scheme": "wikidata", "id": "Q2"}])
    assert two.status_code == 201
    assert len(client.get(_base(elec)).json()["nodes"]) == 4
