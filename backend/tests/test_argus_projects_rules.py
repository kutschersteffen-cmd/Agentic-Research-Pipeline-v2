"""A project's rules: the rules save and the review rules (spec argus-projects, slice 2: AC-28..AC-41)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects import rules, store
from arp.schemas.datapoints import (
    CheckConfig,
    DataPointSchema,
    FieldDataType,
    FieldDefinition,
    SchemaRef,
)

SCHEMA_ID = "esg__src"


def _field(field_id: str, **extra) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=field_id, description="d", data_type=FieldDataType.NUMBER, unit="t",
        extraction_instructions="i", seed_keywords=["k"], **extra)


@pytest.fixture
def esg(pg):
    """`esg` with its own released schema (fields esg__f1 with min 0 and max 100, esg__f2), first audits passed."""
    registry = SchemaRegistry()
    saved = registry.save(DataPointSchema(schema_id=SCHEMA_ID, name="ESG: src", fields=[
        _field("esg__f1", check_config=CheckConfig(min_value=0, max_value=100)), _field("esg__f2")]))
    registry.release(SCHEMA_ID, saved.version, released_by="u")
    for f in saved.fields:
        registry.record_first_audit(f.field_id, f.version, "copied from src")
    store.update_project("esg", "u", schema_ref=SchemaRef(schema_id=SCHEMA_ID, version=1))  # rev 1 -> 2
    return registry


@pytest.fixture
def client(pg):
    yield TestClient(app)


def _put(client, fields):
    return client.put("/api/argus/projects/esg/schema/rules", json={"fields": fields})


def _field_of(registry, version, field_id):
    return next(f for f in registry.get(SCHEMA_ID, version).fields if f.field_id == field_id)


def test_rules_save_makes_the_next_released_version_and_keeps_the_old_one(client, esg):  # AC-28, AC-31
    r = _put(client, {"esg__f1": {"check_config": {"max_value": 80}}})
    assert r.status_code == 200
    body = r.json()
    assert (body["schema_ref"], body["rev"]) == ({"schema_id": SCHEMA_ID, "version": 2}, 3)
    v2 = esg.get(SCHEMA_ID, 2)
    f1 = _field_of(esg, 2, "esg__f1")
    assert v2.release_flag and (f1.check_config.max_value, f1.check_config.min_value, f1.version) == (80, 0, 2)
    assert _field_of(esg, 2, "esg__f2").version == 1
    assert _field_of(esg, 1, "esg__f1").check_config.max_value == 100
    quality = esg.quality("esg__f1", 2)
    assert quality.first_audit_passed and quality.audited_by.endswith("(rules edit)")


def test_the_same_save_twice_changes_nothing_the_second_time(client, esg):  # AC-81
    change = {"esg__f1": {"check_config": {"max_value": 80}}}
    _put(client, change)
    r = _put(client, change)
    assert r.status_code == 200 and (r.json()["schema_ref"]["version"], r.json()["rev"]) == (2, 3)


def test_a_save_after_an_abandoned_draft_takes_the_next_number(client, esg):  # AC-82
    draft = rules.apply_rules(esg.get(SCHEMA_ID, 1), {"esg__f1": {"check_config": {"max_value": 70}}})
    esg.save(draft)  # version 2, a draft that is never adopted
    assert _put(client, {"esg__f1": {"check_config": {"max_value": 60}}}).json()["schema_ref"]["version"] == 3
    assert _put(client, {"esg__f2": {"auto_accept_min": 0.5}}).json()["schema_ref"]["version"] == 4
    assert esg.get(SCHEMA_ID, 4).release_flag


def test_a_null_keeps_the_value_and_a_null_inside_check_config_clears_the_key(client, esg):
    _put(client, {"esg__f1": {"check_config": {"max_value": None}, "auto_accept_min": None, "rules": None}})
    f1 = _field_of(esg, 2, "esg__f1")
    assert (f1.check_config.max_value, f1.check_config.min_value, f1.auto_accept_min) == (None, 0, 0.9)


def test_a_null_on_a_key_that_cannot_be_null_resets_it_to_the_default(client, esg):
    _put(client, {"esg__f1": {"check_config": {"sum_tolerance": 0.2, "sum_of": ["esg__f2"]}}})
    _put(client, {"esg__f1": {"check_config": {"sum_tolerance": None, "sum_of": None, "prior_change_max": None}}})
    cc = _field_of(esg, 3, "esg__f1").check_config
    assert (cc.sum_tolerance, cc.sum_of, cc.prior_change_max) == (0.01, [], None)


def test_a_field_version_is_never_reused_after_an_abandoned_draft(client, esg):
    draft = rules.apply_rules(esg.get(SCHEMA_ID, 1), {"esg__f1": {"check_config": {"max_value": 70}}})
    esg.save(draft)  # schema version 2 carries esg__f1 v2 at max 70 and is never adopted
    assert _put(client, {"esg__f1": {"check_config": {"max_value": 60}}}).status_code == 200
    f1 = _field_of(esg, 3, "esg__f1")
    assert (f1.version, f1.check_config.max_value) == (3, 60)
    assert _field_of(esg, 2, "esg__f1").check_config.max_value == 70


def test_bad_changes_are_422_and_leave_the_version(client, esg):  # AC-29
    rule = {"kind": "requires", "rule_id": "r1", "when_field": "esg__f1", "then_field": "esg__f2"}
    bad = [
        {"nope": {"auto_accept_min": 0.5}},
        {"esg__f1": {"check_config": {"no_such_key": 1}}},
        {"esg__f1": {"check_config": {"part_of": "f2"}}},
        {"esg__f1": {"check_config": {"sum_of": ["esg__f2", "nope"]}}},
        {"esg__f1": {"auto_accept_min": 2}},
        {"esg__f1": {"rules": [rule]}, "esg__f2": {"rules": [rule]}},
        {"esg__f1": {"rules": [{**rule, "rule_id": "r2", "then_field": "esg__missing"}]}},
    ]
    for fields in bad:
        assert _put(client, fields).status_code == 422, fields
    assert store.get_project("esg").schema_ref.version == 1


def test_rules_save_without_a_schema_is_409(client, pg):  # AC-30
    r = _put(client, {"esg__f1": {"auto_accept_min": 0.5}})
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")


def test_a_viewer_cannot_save_rules(client, esg):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    try:
        assert _put(client, {"esg__f1": {"auto_accept_min": 0.5}}).status_code == 403
        assert client.put("/api/argus/projects/esg/review-rules", json={"sample_pct": 5}).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert store.get_project("esg").rev == 2


def test_review_rules_replace_and_raise_rev_once(client, esg):  # AC-39
    r = client.put("/api/argus/projects/esg/review-rules", json={"sample_pct": 20, "always_review_fields": ["esg__f1"]})
    assert r.status_code == 200 and r.json()["review"] == {"sample_pct": 20, "always_review_fields": ["esg__f1"]}
    assert r.json()["rev"] == 3
    again = client.put("/api/argus/projects/esg/review-rules", json={"sample_pct": 20, "always_review_fields": ["esg__f1"]})
    assert again.json()["rev"] == 3


@pytest.mark.parametrize("body", [{"sample_pct": 101}, {"sample_pct": -1}, {"always_review_fields": ["esg__missing"]}])
def test_bad_review_rules_are_422_and_change_nothing(client, esg, body):  # AC-39
    assert client.put("/api/argus/projects/esg/review-rules", json=body).status_code == 422
    assert store.get_project("esg").review.sample_pct == 0 and store.get_project("esg").rev == 2
