"""Design Studio screen rules API (spec design-studio-redesign, slice 5: AC-46, AC-90..AC-99, AC-108)."""

from __future__ import annotations

import pytest

from tests import test_design_studio_frameworks as fw

client = fw.client  # the same app and users as the frameworks tests; pytest finds the fixture by this name
as_, make, url = fw.as_, fw.make, fw.url
RULES = "/api/design-studio/screen-rules"
NEW = {"metric_id": "market_value_eur", "comparator": "gt", "threshold": 40000000}


def rule(client, name="rule", user="analyst1", **fields) -> dict:
    res = client.post(RULES, json={"name": name, **NEW, **fields}, headers=as_(user))
    assert res.status_code == 201, res.text
    return res.json()


def ratified(client, name="rule") -> dict:
    doc = rule(client, name)
    res = client.post(f"{RULES}/{doc['rule_id']}/ratify", headers=as_("approver1"))
    assert res.status_code == 200, res.text
    return res.json()


def test_create_starts_a_draft(client):
    doc = rule(client, "AC-90")
    assert (doc["status"], doc["author"], doc["ratified_by"], doc["threshold"]) == ("draft", "analyst1", None, 40000000.0)
    assert len(doc["rule_id"]) == len("srule_") + 12 and doc["rule_id"].startswith("srule_")


@pytest.mark.parametrize("change, detail", [
    ({"metric_id": "nope"}, "unknown field or metric: nope"),
    ({"comparator": "eq"}, None), ({"name": "  "}, None), ({"threshold": "ten"}, None),
])
def test_create_refuses_bad_input(client, change, detail):
    res = client.post(RULES, json={"name": "AC-91", **NEW, **change}, headers=as_("analyst1"))
    assert res.status_code == 422
    assert detail is None or res.json()["detail"] == detail


def test_create_refuses_a_name_in_use_ignoring_case(client):
    rule(client, "AC-92 a")
    res = client.post(RULES, json={"name": "AC-92 A", **NEW}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (409, "A screen rule with this name exists.")


def test_ratify_needs_a_second_approver(client):
    doc = rule(client, "AC-93")
    res = client.post(f"{RULES}/{doc['rule_id']}/ratify", headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (403, "Only an approver can ratify.")
    mine = rule(client, "AC-94", user="approver1")
    res = client.post(f"{RULES}/{mine['rule_id']}/ratify", headers=as_("approver1"))
    assert (res.status_code, res.json()["detail"]) == (403, "A second person must ratify this rule.")


def test_ratify_once(client):
    doc = rule(client, "AC-95")
    ok = client.post(f"{RULES}/{doc['rule_id']}/ratify", headers=as_("approver1"))
    assert (ok.status_code, ok.json()["status"], ok.json()["ratified_by"]) == (200, "ratified", "approver1")
    assert ok.json()["ratified_at"]
    again = client.post(f"{RULES}/{doc['rule_id']}/ratify", headers=as_("approver2"))
    assert (again.status_code, again.json()["detail"]) == (409, "Rule already ratified.")


def test_delete_a_draft_but_not_a_ratified_rule(client):
    kept, gone = ratified(client, "AC-96"), rule(client, "AC-97")
    res = client.delete(f"{RULES}/{kept['rule_id']}", headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (409, "A ratified rule cannot be deleted.")
    assert client.delete(f"{RULES}/{gone['rule_id']}", headers=as_("analyst1")).status_code == 204
    ids = [r["rule_id"] for r in client.get(RULES).json()["rules"]]
    assert kept["rule_id"] in ids and gone["rule_id"] not in ids


def test_unknown_rule_is_404(client):
    for call in (lambda: client.post(f"{RULES}/srule_000000000000/ratify", headers=as_("approver1")),
                 lambda: client.delete(f"{RULES}/srule_000000000000", headers=as_("analyst1"))):
        assert call().status_code == 404


def test_list_is_newest_first(client):
    first, second = rule(client, "AC-99 a"), rule(client, "AC-99 b")
    ids = [r["rule_id"] for r in client.get(RULES, headers=as_("viewer1")).json()["rules"]]
    assert ids.index(second["rule_id"]) < ids.index(first["rule_id"])


def test_a_framework_refuses_a_screen_rule_it_does_not_know(client):
    doc = make(client, "AC-46")
    res = client.put(url(doc), json={"rule_ids": ["srule_000000000000"]}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (422, "Unknown screen rule: srule_000000000000.")
    known = ratified(client, "AC-108")
    saved = client.put(url(doc), json={"rule_ids": [known["rule_id"]]}, headers=as_("analyst1"))
    assert saved.json()["rule_ids"] == [known["rule_id"]]


def test_a_framework_drops_a_rule_deleted_since_and_repeats(client):
    """A draft rule can be deleted after a framework picked it: the framework still saves, without the dead id."""
    doc = make(client, "AC-46b")
    gone, kept = rule(client, "AC-46b rule"), rule(client, "AC-46b kept")
    both = [gone["rule_id"], kept["rule_id"], kept["rule_id"]]
    assert client.put(url(doc), json={"rule_ids": both}, headers=as_("analyst1")).json()["rule_ids"] == both[:2]
    client.delete(f"{RULES}/{gone['rule_id']}", headers=as_("analyst1"))
    res = client.put(url(doc), json={"unit": "t", "rule_ids": both[:2]}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["rule_ids"]) == (200, [kept["rule_id"]])


def test_threshold_must_be_a_finite_number(client):
    for raw in ("NaN", "Infinity", "-Infinity"):
        body = f'{{"name": "AC-91 inf", "metric_id": "market_value_eur", "comparator": "gt", "threshold": {raw}}}'
        res = client.post(RULES, content=body, headers={**as_("analyst1"), "content-type": "application/json"})
        assert res.status_code == 422, raw
