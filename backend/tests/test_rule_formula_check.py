"""`POST /api/extraction/rules/formula/check` and what saving and releasing say about a formula rule (spec rule-formulas, slice 1)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.db.fields import SchemaRegistry
from tests.schema_filled import filled
from tests.test_rule_formulas import AT_MOST_THREE, BROKEN, KEPT, NAME, _schema

URL = "/api/extraction/rules/formula/check"


@pytest.fixture
def client(pg):
    yield TestClient(app)
    app.dependency_overrides.clear()


def _check(client, **body) -> dict:
    r = client.post(URL, json={"schema": _schema().model_dump(mode="json"), "field_id": "b", **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_formula_is_read_said_and_tried(client):  # AC-1, AC-2, AC-8
    got = _check(client, formula="[green capex]<=3*[Taxonomy-aligned capex]", only_if="[Claims progress]", sectors=["351"],
                 examples=[{"values": {**e["values"], "c": True}} for e in (KEPT, BROKEN)] + [{"values": {"c": False, "other": 1}}, {"values": {}}])
    assert got["error"] is None and got["test"] == AT_MOST_THREE
    assert (got["formula"], got["only_if_text"]) == ("[Green capex] <= 3 * [Taxonomy-aligned capex]", "[Claims progress] = yes")
    assert got["sentence"] == "If Claims progress is yes: Green capex is not larger than 3 × Taxonomy-aligned capex (only sectors 351)"
    assert [(r["key"], r["years_back"], r["list"]) for r in got["reads"]] == [("c", 0, False), ("b", 0, False), ("t", 0, False)]
    assert [(r["outcome"], r["reason"]) for r in got["results"]] == [("kept", None), ("broken", None), ("does_not_apply", None), ("not_checked", "missing")]


def test_a_mistake_is_an_answer_not_an_error(client):  # AC-17, AC-22
    got = _check(client, formula="[Scope 9] > 1", examples=[{"values": {}}])
    assert got["error"] == {"part": "formula", "message": "No field “Scope 9” in this schema.", "start": 0, "end": 9, "unknown": "Scope 9"}
    assert (got["sentence"], got["results"]) == (None, [])
    assert _check(client, formula="[Scope 1] > 1", only_if="[Scope 1] >")["error"]["part"] == "only_if"
    assert _check(client, formula="1 " * 1001)["error"]["message"] == "The formula is too long. Split it into two rules."
    assert _check(client)["error"]["part"] == "formula"  # an empty text


def test_a_stored_rule_is_sent_in_place_of_its_text(client):  # AC-24
    rule = {"rule_id": "r1", "kind": "formula", "test": AT_MOST_THREE, "examples": [KEPT]}
    got = _check(client, rule=rule)
    assert got["formula"] == "[Green capex] <= 3 * [Taxonomy-aligned capex]" and [r["outcome"] for r in got["results"]] == ["kept"]


def test_a_request_no_formula_needs_is_refused(client):
    schema = _schema().model_dump(mode="json")
    for wrong in ({"rule": {"rule_id": "r1", "kind": "formula", "test": {}}}, {"sectors": [""]}, {"examples": [{"values": {"b": 10**400}}]}):
        assert client.post(URL, json={"schema": schema, "formula": "[Green capex] > 1", **wrong}).status_code == 422


def test_the_longest_tree_can_be_sent_back(client):
    """JSON nesting has its own limit; the deepest formula ARP reads stays below it."""
    text = "not " * 45 + "[Claims progress]"
    tree = _check(client, formula=text)["test"]
    assert _check(client, rule={"rule_id": "r1", "kind": "formula", "test": tree})["test"] == tree


def test_a_viewer_cannot_check(client):  # AC-47
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert client.post(URL, json={"schema": _schema().model_dump(mode="json"), "formula": "1 = 1"}).status_code == 403


def test_a_release_without_fitting_examples_is_refused(client):  # AC-28, AC-30
    registry = SchemaRegistry()
    saved = registry.save(_draft(_schema()))
    url = f"/api/extraction/schemas/{saved.schema_id}/versions/{saved.version}/release"
    r = client.post(url)
    assert (r.status_code, r.json()["detail"]) == (422, f"{NAME} needs one example that is kept and one that is broken.")
    assert not registry.get(saved.schema_id, saved.version).release_flag
    registry.save_draft(registry.get(saved.schema_id), _draft(_schema(examples=[KEPT, BROKEN])))
    r = client.post(url)
    assert r.status_code == 422 and r.json()["detail"].startswith("“Green capex” is not filled yet: Whose value, ")  # the examples come first, then the template
    registry.save_draft(registry.get(saved.schema_id), _draft(filled(_schema(examples=[KEPT, BROKEN]))))
    assert client.post(url).status_code == 200


def _draft(schema):
    return schema.model_copy(update={"fields": [f.model_copy(update={"status": "draft"}) for f in schema.fields]})
