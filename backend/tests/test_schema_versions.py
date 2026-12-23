"""schema-workbench-a slice 1, backend: saving a draft in place (AC-17 to AC-22), the versions list (AC-25) and the field
names of the overview (AC-4)."""

from __future__ import annotations

import pytest

from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.schema_versions import field_changes
from arp.job_runtime.job_manager import JobManager
from arp.schemas.datapoints import DataPointSchema
from tests.test_definitions_schemas import _field
from tests.test_theme_graph_pg import client, elec  # noqa: F401  (fixtures)

URL = "/api/extraction/schemas/sch_a"


@pytest.fixture
def registry(pg) -> SchemaRegistry:
    registry = SchemaRegistry(pg)
    registry.save(DataPointSchema(schema_id="sch_a", name="Alpha", fields=[_field("a_one"), _field("a_two")]))
    return registry


def _body(schema: DataPointSchema) -> dict:
    return schema.model_dump(mode="json")


def _renamed(schema: DataPointSchema, name: str) -> dict:
    return _body(schema) | {"name": name}


def _with_instructions(schema: DataPointSchema, text: str) -> dict:
    """`schema` with other instructions on its second field."""
    body = _body(schema)
    body["fields"][1]["extraction_instructions"] = text
    return body


def _save(client, base: DataPointSchema, schema: dict):  # noqa: F811
    return client.put(f"{URL}/draft", json={"base": _body(base), "schema": schema})


def test_an_unused_draft_is_replaced_and_keeps_its_number(registry, client):  # noqa: F811  # AC-17, AC-10
    first = _save(client, registry.get("sch_a"), _with_instructions(registry.get("sch_a"), "Use table 4."))
    second = _save(client, registry.get("sch_a"), _with_instructions(registry.get("sch_a"), "Use table 5."))
    assert (first.status_code, second.status_code) == (200, 200)
    stored = registry.get("sch_a")
    assert (stored.version, stored.fields[1].extraction_instructions) == (1, "Use table 5.")
    assert [f.version for f in stored.fields] == [1, 1]
    assert [v["version"] for v in client.get(f"{URL}/versions").json()["versions"]] == [1]


def test_a_released_version_gets_a_successor(registry, client):  # noqa: F811  # AC-18, AC-21b
    registry.release("sch_a", 1, released_by="x")
    assert _save(client, registry.get("sch_a"), _with_instructions(registry.get("sch_a"), "one")).json()["version"] == 2
    assert _save(client, registry.get("sch_a"), _with_instructions(registry.get("sch_a"), "two")).json()["version"] == 2
    draft = registry.get("sch_a")
    assert [(f.version, f.status.value) for f in draft.fields] == [(1, "released"), (2, "draft")]  # raised once, not per save
    assert registry.get("sch_a", 1).fields[1].extraction_instructions == "i"


def test_a_draft_a_run_used_gets_a_successor(registry, client, pg, tmp_path):  # noqa: F811  # AC-19
    JobManager(RunStore(pg, tmp_path)).create_run("extraction", {"schema_version": "sch_a:v1", "trial": True}, 0)
    assert _save(client, registry.get("sch_a"), _renamed(registry.get("sch_a"), "Beta")).json()["version"] == 2
    assert registry.get("sch_a", 1).name == "Alpha"


def test_a_draft_changed_by_someone_else_is_not_overwritten(registry, client):  # noqa: F811  # AC-20
    loaded = registry.get("sch_a")
    _save(client, loaded, _renamed(loaded, "Beta"))
    late = _save(client, loaded, _renamed(loaded, "Gamma"))
    assert (late.status_code, late.json()["detail"]) == (409, "Beta was changed since you opened it. Reload before saving.")
    assert registry.get("sch_a").name == "Beta"


def test_the_same_content_again_saves_nothing(registry, client):  # noqa: F811
    loaded = registry.get("sch_a")
    _save(client, loaded, _renamed(loaded, "Beta"))
    assert _save(client, loaded, _renamed(loaded, "Beta")).json()["version"] == 1  # a repeated request


def test_a_new_field_keeps_its_version_and_a_removed_one_leaves(registry, client):  # noqa: F811
    loaded = registry.get("sch_a")
    grown = _body(loaded) | {"fields": [*_body(loaded)["fields"], _field("a_three").model_dump(mode="json")]}
    _save(client, loaded, grown)
    shrunk = registry.get("sch_a")
    _save(client, shrunk, _body(shrunk) | {"fields": _body(shrunk)["fields"][1:]})
    assert [(f.field_id, f.version) for f in registry.get("sch_a").fields] == [("a_two", 1), ("a_three", 1)]


def test_a_field_back_after_its_removal_gets_a_higher_version(registry, client):  # noqa: F811
    registry.release("sch_a", 1, released_by="x")
    v1 = registry.get("sch_a")
    _save(client, v1, _body(v1) | {"fields": _body(v1)["fields"][:1]})
    registry.release("sch_a", 2, released_by="x")
    _save(client, registry.get("sch_a"), _with_instructions(v1, "again"))
    assert [f.version for f in registry.get("sch_a").fields] == [1, 2]


def test_who_and_what_may_not_be_saved(registry, client):  # noqa: F811  # AC-21
    loaded = registry.get("sch_a")
    other = _body(loaded) | {"schema_id": "sch_b"}
    assert _save(client, loaded, other).status_code == 422
    unknown = client.put("/api/extraction/schemas/sch_b/draft", json={"base": other, "schema": other})
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "Schema not found")
    assert client.get("/api/extraction/schemas/sch_b/versions").status_code == 404


def test_versions_say_what_changed(registry, client):  # noqa: F811  # AC-25
    registry.release("sch_a", 1, released_by="approver1")
    v1 = registry.get("sch_a")
    body = _with_instructions(v1, "other")
    _save(client, v1, body | {"fields": [*body["fields"], _field("a_three").model_dump(mode="json")]})
    newest, first = client.get(f"{URL}/versions").json()["versions"]
    assert newest == {"version": 2, "state": "draft", "current": False, "field_count": 3, "added": 1, "removed": 0, "changed": 1,
                      "released_at": None, "released_by": None}
    assert (first["state"], first["current"], first["added"], first["changed"], first["released_by"]) == ("released", True, 0, 0, "approver1")


def test_field_changes_ignore_lifecycle_only_differences():
    old = DataPointSchema(schema_id="s", name="n", fields=[_field("a_one"), _field("a_two")])
    new = old.model_copy(update={"fields": [_field("a_one", version=3)]})
    assert field_changes(old, new) == {"added": 0, "removed": 1, "changed": 0}


def test_overview_names_the_fields(registry, client):  # noqa: F811  # AC-4
    row = next(r for r in client.get("/api/extraction/schemas/overview").json() if r["schema_id"] == "sch_a")
    assert (row["field_count"], row["field_names"]) == (2, ["a_one", "a_two"])
