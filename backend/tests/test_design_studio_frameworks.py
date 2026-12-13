"""Design Studio frameworks API (spec design-studio-redesign, slice 2: AC-20..AC-33, AC-41..AC-44)."""

from __future__ import annotations

import copy

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.domains.transition.frameworks import default_scoring

BASE = "/api/design-studio/frameworks"
USERS = {"analyst1": "analyst", "analyst2": "analyst", "approver1": "approver", "approver2": "approver", "viewer1": "viewer"}


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_TAXONOMIES_DIR", str(tmp_path / "tax"))
    get_settings.cache_clear()
    wire()

    def who(request: Request) -> Principal:
        name = request.headers.get("x-user", "analyst1")
        return Principal(user_id=name, name=name, role=USERS[name])

    app.dependency_overrides[current_user] = who
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def as_(user: str) -> dict:
    return {"x-user": user}


def make(client, name="fw", **fields) -> dict:
    res = client.post(BASE, json={"name": name, "theme": {"source": "blank"}, **fields}, headers=as_("analyst1"))
    assert res.status_code == 201, res.text
    return res.json()


def complete(client, name="fw") -> dict:
    return make(client, name, sectors=["Power"], schema_id="transition_plan_indicators")


def url(doc: dict, tail: str = "", version: int | None = None) -> str:
    return f"{BASE}/{doc['framework_id']}/versions/{version or doc['version']}{tail}"


def live(client, name="fw") -> dict:
    doc = complete(client, name)
    assert client.post(url(doc, "/submit"), headers=as_("analyst1")).status_code == 200
    res = client.post(url(doc, "/ratify"), headers=as_("approver1"))
    assert res.status_code == 200, res.text
    return res.json()


def test_seeded_climate_transition_is_live(client):
    res = client.get(BASE, headers=as_("viewer1"))
    assert res.status_code == 200
    row = next(f for f in res.json()["frameworks"] if f["framework_id"] == "fw_climate_transition")
    assert (row["name"], row["status"], row["live_version"], row["schema_id"]) == (
        "Climate transition", "live", 1, "transition_plan_indicators")


def test_create_blank_has_the_default_scoring(client):
    doc = make(client, "AC-21 a")
    assert doc["framework_id"].startswith("fw_") and len(doc["framework_id"]) == 15
    assert (doc["version"], doc["status"], doc["author"]) == (1, "draft", "analyst1")
    assert doc["scoring"] == default_scoring()


def test_create_refuses_a_name_in_use_ignoring_case(client):
    res = client.post(BASE, json={"name": "climate TRANSITION"}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (409, "A framework with this name exists.")


def test_create_refuses_a_blank_name_and_an_unknown_theme(client):
    assert client.post(BASE, json={"name": "  "}, headers=as_("analyst1")).status_code == 422
    theme = {"source": "theme_lab", "taxonomy_id": "tax_nope", "taxonomy_version": 1}
    res = client.post(BASE, json={"name": "AC-23", "theme": theme}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (422, "Unknown Theme Lab theme: tax_nope.")


def test_create_as_copy_takes_the_unsent_fields(client):
    theme = {"source": "copy", "framework_id": "fw_climate_transition", "version": 1}
    doc = client.post(BASE, json={"name": "AC-24", "theme": theme}, headers=as_("analyst1")).json()
    seed = client.get(f"{BASE}/fw_climate_transition").json()
    for key in ("standards", "sectors", "regions", "unit", "schema_id", "pillars", "scoring"):
        assert doc[key] == seed[key]
    missing = {**theme, "framework_id": "fw_000000000000"}
    assert client.post(BASE, json={"name": "AC-43", "theme": missing}, headers=as_("analyst1")).status_code == 422


def test_only_the_author_edits_a_draft(client):
    doc = make(client, "AC-25")
    res = client.put(url(doc), json={"unit": "t"}, headers=as_("approver1"))
    assert (res.status_code, res.json()["detail"]) == (403, "Only the author can edit this draft.")
    assert client.put(url(doc), json={"unit": "t"}, headers=as_("analyst1")).json()["unit"] == "t"
    assert client.put(url(doc, version=9), json={"unit": "t"}).status_code == 404


def test_submit_checks_in_order(client):
    doc = make(client, "AC-26")
    res = client.post(url(doc, "/submit"), headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (422, "Pick at least one sector.")
    client.put(url(doc), json={"sectors": ["Power"]})
    assert client.post(url(doc, "/submit")).json()["detail"] == "Pick a schema."
    client.put(url(doc), json={"schema_id": "nope"})
    scoring = default_scoring()
    scoring["components"][0]["weight"] = 15
    client.put(url(doc), json={"scoring": scoring})
    assert client.post(url(doc, "/submit")).json()["detail"] == "Weights must add up to 100."
    client.put(url(doc), json={"scoring": default_scoring()})
    assert client.post(url(doc, "/submit")).json()["detail"] == "Unknown schema: nope."


def test_bad_scoring_is_refused_and_good_rules_keep_their_order(client):
    doc = make(client, "AC-27b")
    bad_rule = {"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "red", "action": "cap", "amount": 55}
    bad_grades = [{"grade": "A", "min": 50}, {"grade": "B", "min": 60}, {"grade": "C", "min": 0}]
    bad_letter = {"reads": "metric", "field": "waci", "comparator": "gt", "value": 600, "action": "set_grade", "amount": "Z"}
    no_value = {"reads": "metric", "field": "waci", "comparator": "gt", "value": "", "action": "cap", "amount": 0}
    for change, detail in (({"rules": [bad_rule]}, None), ({"grades": bad_grades}, "Grades must step down to 0."),
                           ({"rules": [bad_letter]}, None), ({"rules": [no_value]}, "A rule that compares needs a value."),
                           ({"rules": [{**no_value, "value": None}]}, "A rule that compares needs a value.")):
        res = client.put(url(doc), json={"scoring": {**default_scoring(), **change}})
        assert res.status_code == 422
        assert detail is None or res.json()["detail"] == detail
    rules = [{"reads": "indicator", "field": "tp_target_scope", "comparator": "missing", "value": None,
              "action": "set_grade", "amount": "C"},
             {"reads": "metric", "field": "waci", "comparator": "gt", "value": 600, "action": "subtract", "amount": 10}]
    assert client.put(url(doc), json={"scoring": {**default_scoring(), "rules": rules}}).status_code == 200
    assert client.get(url(doc).rsplit("/versions", 1)[0]).json()["scoring"]["rules"] == rules


def test_a_submitted_version_cannot_be_edited(client):
    doc = complete(client, "AC-28")
    assert client.post(url(doc, "/submit"), headers=as_("analyst1")).json()["status"] == "to_ratify"
    res = client.put(url(doc), json={"unit": "t"}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (409, "Only a draft can be edited.")


def test_ratify_needs_an_approver_and_makes_the_version_live(client):
    doc = complete(client, "AC-29")
    client.post(url(doc, "/submit"), headers=as_("analyst1"))
    res = client.post(url(doc, "/ratify"), headers=as_("analyst2"))
    assert (res.status_code, res.json()["detail"]) == (403, "Only an approver can ratify.")
    ok = client.post(url(doc, "/ratify"), headers=as_("approver1"))
    assert (ok.status_code, ok.json()["status"], ok.json()["ratified_by"]) == (200, "live", "approver1")
    listed = next(f for f in client.get(BASE).json()["frameworks"] if f["framework_id"] == doc["framework_id"])
    assert listed["live_version"] == 1


def test_the_author_cannot_ratify_their_own_framework(client):
    doc = client.post(BASE, json={"name": "AC-29c", "sectors": ["Power"], "schema_id": "transition_plan_indicators"},
                      headers=as_("approver1")).json()
    client.post(url(doc, "/submit"), headers=as_("approver1"))
    res = client.post(url(doc, "/ratify"), headers=as_("approver1"))
    assert (res.status_code, res.json()["detail"]) == (403, "A second person must ratify this framework.")
    assert client.post(url(doc, "/ratify"), headers=as_("approver2")).status_code == 200


def test_a_new_version_retires_the_live_one(client):
    first = live(client, "AC-31")
    v2 = client.post(f"{BASE}/{first['framework_id']}/versions", headers=as_("analyst1"))
    assert (v2.status_code, v2.json()["version"], v2.json()["status"], v2.json()["ratified_by"]) == (201, 2, "draft", None)
    for key in ("name", "standards", "sectors", "regions", "unit", "schema_id", "pillars", "scoring", "rule_ids",
                "description", "theme"):
        assert v2.json()[key] == first[key]
    again = client.post(f"{BASE}/{first['framework_id']}/versions", headers=as_("analyst1"))
    assert (again.status_code, again.json()["detail"]) == (409, "This framework already has an open version.")
    client.post(url(first, "/submit", 2), headers=as_("analyst1"))
    client.post(url(first, "/ratify", 2), headers=as_("approver1"))
    assert client.get(f"{BASE}/{first['framework_id']}?version=1").json()["status"] == "retired"
    listed = next(f for f in client.get(BASE).json()["frameworks"] if f["framework_id"] == first["framework_id"])
    assert (listed["version"], listed["live_version"]) == (2, 2)


def test_return_sends_a_submitted_version_back_to_draft(client):
    doc = complete(client, "AC-33")
    assert client.post(url(doc, "/return"), headers=as_("approver1")).status_code == 409
    client.post(url(doc, "/submit"), headers=as_("analyst1"))
    assert client.post(url(doc, "/return"), headers=as_("analyst2")).status_code == 403
    res = client.post(url(doc, "/return"), headers=as_("approver1"))
    assert (res.status_code, res.json()["status"]) == (200, "draft")


def test_only_the_author_deletes_a_draft(client):
    doc = make(client, "AC-41")
    assert client.delete(url(doc), headers=as_("approver1")).status_code == 403
    assert client.delete(url(doc), headers=as_("analyst1")).status_code == 204
    assert client.get(f"{BASE}/{doc['framework_id']}").status_code == 404


def test_the_seeded_live_version_cannot_be_deleted(client):
    assert client.delete(f"{BASE}/fw_climate_transition/versions/1", headers=as_("analyst1")).status_code == 409
    assert client.get(f"{BASE}/fw_climate_transition?version=9").status_code == 404


def test_theme_lab_theme_is_accepted_when_the_taxonomy_exists(client):
    from arp.api.deps import get_taxonomy_store
    from arp.schemas.taxonomy import DerivationMethod
    from arp.schemas.thematic import ThemeDefinition

    tax = get_taxonomy_store().create("AC-35 tax", ThemeDefinition(name="AC-35 tax", description="test", activities=[]),
                                      DerivationMethod.LLM_DRAFT)
    theme = {"source": "theme_lab", "taxonomy_id": tax.taxonomy_id, "taxonomy_version": tax.version}
    res = client.post(BASE, json={"name": "AC-35", "theme": theme}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["theme"]["taxonomy_id"]) == (201, tax.taxonomy_id)


def test_defaults_are_not_shared_between_frameworks(client):
    first, second = make(client, "one"), make(client, "two")
    changed = copy.deepcopy(first["scoring"])
    changed["components"][0]["weight"] = 30
    client.put(url(first), json={"scoring": changed})
    assert client.get(f"{BASE}/{second['framework_id']}").json()["scoring"] == default_scoring()
