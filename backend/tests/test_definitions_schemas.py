"""schema-workbench slice 3, backend: `GET /api/extraction/schemas/overview` (AC-48 to AC-50, AC-103) and the taxonomy schema with
graph terms (AC-51 to AC-56, AC-104, AC-105)."""

from __future__ import annotations

from arp.api import deps
from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.presets.registry import PRESETS, install_preset
from arp.research.taxonomy_schema import build_taxonomy_schema, bump_changed_fields
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from tests.test_theme_graph_pg import QUOTED, _approve, _base, _edge, _node, client, elec  # noqa: F401  (fixtures)
from tests.theme_graph_setup import start_graph


def _field(field_id="f1", **kw) -> FieldDefinition:
    return FieldDefinition(**{"field_id": field_id, "name": field_id, "description": "d", "data_type": FieldDataType.STRING,
                              "extraction_instructions": "i", **kw})


def _schema(schema_id="sch_a", name="Alpha", **kw) -> DataPointSchema:
    return DataPointSchema(schema_id=schema_id, name=name, fields=[_field()], **kw)


def test_overview_has_workspace_state_and_order(pg, client, elec):  # noqa: F811  # AC-48, AC-49, AC-50, AC-103
    registry = SchemaRegistry(pg)
    for preset_id in PRESETS:
        install_preset(preset_id, registry)
    registry.save(_schema("sch_ghost_v1", "zzz Ghost"))
    registry.save(_schema("sch_a", "alpha"))
    registry.release("sch_a", 1, released_by="approver")
    registry.save(_schema("sch_a", "alpha").model_copy(update={"fields": [_field(), _field("f2")]}))
    store = app.dependency_overrides[deps.get_taxonomy_store]()
    store.ratify(elec, 1, "tester")
    registry.save(build_taxonomy_schema(store.get(elec, 1)))

    rows = {r["schema_id"]: r for r in client.get("/api/extraction/schemas/overview").json()}
    assert rows["sch_a"] | {"latest_version": 2} == rows["sch_a"]
    assert (rows["sch_a"]["state"], rows["sch_a"]["latest_released_version"], rows["sch_a"]["field_count"]) == ("draft", 1, 2)
    assert rows[f"sch_{elec}_v1"]["workspace"] == "R&D Lab"
    assert rows["sch_ghost_v1"]["workspace"] == "Argus"  # a taxonomy-shaped id with no taxonomy behind it
    ordered = list(rows.values())
    assert [r["workspace"] for r in ordered] == sorted((r["workspace"] for r in ordered), key=["Argus", "R&D Lab", "Transition"].index)
    argus = [r["name"].casefold() for r in ordered if r["workspace"] == "Argus"]
    assert argus == sorted(argus)


def test_rulebook_row_is_read_only(pg, client):  # noqa: F811  # AC-48
    SchemaRegistry(pg).save(_schema("sch_transition_rulebook", "Transition rule book"))
    row = next(r for r in client.get("/api/extraction/schemas/overview").json() if r["schema_id"] == "sch_transition_rulebook")
    assert (row["workspace"], row["state"], row["read_only"]) == ("Transition", "read-only", True)


def test_a_stored_body_without_graph_keywords_reads_as_empty(pg):  # AC-51
    registry = SchemaRegistry(pg)
    registry.save(_schema())
    assert registry.get("sch_a").fields[0].graph_keywords == []


def _graph(client, elec):  # noqa: F811
    """ELEC with an approved `PRODUCES` edge from activity `act_ev` to the approved node `PEM stack` (one synonym)."""
    assert start_graph(elec).status_code == 201
    nodes = {n["name"]: n["node_id"] for n in client.get(_base(elec)).json()["nodes"]}
    stack = _node(elec, name="PEM stack", synonyms=["proton exchange membrane stack"], **QUOTED).json()["node_id"]
    _approve(client, elec, stack)
    edge = _edge(client, elec, relation="PRODUCES", from_node_id=nodes["EV manufacturing"], to_node_id=stack, **QUOTED).json()["edge_id"]
    _approve(client, elec, edge)
    app.dependency_overrides[deps.get_taxonomy_store]().ratify(elec, 1, "tester")


def _fields(schema: dict, activity: str) -> list[dict]:
    return [f for f in schema["fields"] if f"_{activity}_" in f["field_id"]]


def test_graph_terms_widen_the_activity_search_words(client, elec):  # noqa: F811  # AC-53, AC-56, AC-104
    _graph(client, elec)
    plain = client.post(f"/api/taxonomies/{elec}/versions/1/schema")
    assert plain.status_code == 200 and plain.json()["version"] == 1
    assert all(f["graph_keywords"] == [] for f in plain.json()["fields"])
    res = client.post(f"/api/taxonomies/{elec}/versions/1/schema", params={"graph_terms": True})
    assert res.status_code == 200 and res.json()["version"] == 2
    ev, cell = _fields(res.json(), "act_ev"), _fields(res.json(), "act_cell")
    assert len(ev) == 16
    for f in ev:
        assert f["graph_keywords"] == ["EV manufacturing", "PEM stack", "proton exchange membrane stack"]
        assert f["seed_keywords"][:3] == f["graph_keywords"]
        assert f["version"] == 2
    assert cell and all(f["graph_keywords"] == [] and f["version"] == 1 for f in cell)
    again = client.post(f"/api/taxonomies/{elec}/versions/1/schema", params={"graph_terms": True})
    assert again.json()["version"] == 2  # nothing changed: the latest comes back


def test_a_version_without_a_graph_gets_no_graph_terms(client, elec):  # noqa: F811  # AC-105
    app.dependency_overrides[deps.get_taxonomy_store]().ratify(elec, 1, "tester")
    plain = client.post(f"/api/taxonomies/{elec}/versions/1/schema").json()
    res = client.post(f"/api/taxonomies/{elec}/versions/1/schema", params={"graph_terms": True})
    assert res.status_code == 200 and res.json() == plain


def test_graph_words_equal_to_a_seed_keyword_are_not_added():  # AC-54
    from tests.test_stage_evidence_schema import _taxonomy

    taxonomy = _taxonomy()
    built = build_taxonomy_schema(taxonomy, {"act_a": ["Electrolyser", "PEM stack", "pem STACK"], "act_b": []})
    first = built.fields[0]
    assert first.graph_keywords == ["PEM stack"]
    assert first.seed_keywords[:2] == ["electrolyser", "PEM stack"]
    assert built.fields[16].graph_keywords == []
    assert build_taxonomy_schema(taxonomy, None).fields == build_taxonomy_schema(taxonomy, {}).fields


def test_bump_changed_fields_versions_against_the_latest():  # AC-107
    latest = _schema().model_copy(update={"fields": [_field("f1", version=2), _field("f2", version=3)]})
    edited = latest.model_copy(update={"fields": [_field("f1", version=1, extraction_instructions="x"), _field("f2", version=1), _field("f3")]})
    bumped = bump_changed_fields(edited, latest)
    assert [(f.field_id, f.version) for f in bumped.fields] == [("f1", 3), ("f2", 3), ("f3", 1)]
    assert bump_changed_fields(edited, None) == edited
