"""Spec theme-lab-schema-rules, slice 2: the standard rules of level 2 in the draft of a theme. Real Postgres; no model."""

from __future__ import annotations

from arp.api.auth import Principal
from arp.core.rule_formula import parse
from arp.db.fields import SchemaRegistry
from arp.domains.rd_lab.theme_builder import standard_rules
from arp.research.taxonomy_schema import build_taxonomy_schema
from arp.schemas.rules import FormulaRule
from tests import test_theme_lab_draft_schema as base
from tests.test_theme_builder_api import ANA, BEN, at

lab, env = base.lab, base.env  # the fixtures of the draft schema tests
APPROVE, BOXES, ProposedBox, _Model, approve, put, read = base.APPROVE, base.BOXES, base.ProposedBox, base._Model, base.approve, base.put, base.read  # noqa: SLF001

STAGE = "stage_commercial"


def standard(view: dict) -> dict[str, list[str]]:
    """Field id -> the ids of the standard rules it holds."""
    return {f["field_id"]: [r["rule_id"] for r in f["rules"] if r["rule_id"].startswith("std_")] for f in view["schema"]["fields"] if any(r["rule_id"].startswith("std_") for r in f["rules"])}


def post(lab, status: int = 200):
    return lab.call("POST", f"{at(lab.state)}/schema-draft/standard-rules", None, status)


def test_a_fresh_schema_has_the_five_standard_rules_and_can_be_released(lab):  # AC-8, AC-9
    view = read(lab)
    held = standard(view)
    names = {r.removeprefix("std_").removesuffix(f"_{a.activity_id}") for rules in held.values() for r in rules for a in (lab.m, lab.p) if r.endswith(f"_{a.activity_id}")}
    assert names == {"market_share", "market_revenue", "market_milestone", "revenue_pct_sum", "capex_pct_sum"}
    assert sum(len(r) for r in held.values()) == 10 and view["standard_missing"] == 0
    approve(lab, view)
    assert read(lab)["approved"]["version"] == 1


def fields_of(view: dict) -> dict[str, dict]:
    return {f["field_id"]: f for f in view["schema"]["fields"]}


def save(lab, view: dict, edit) -> dict:
    """The draft as the Workbench stores it, with every field passed through `edit`."""
    schema = {**view["schema"], "fields": [edit(f) for f in view["schema"]["fields"]]}
    res = lab.http.put(f"/api/extraction/schemas/{view['schema']['schema_id']}/draft", json={"base": view["schema"], "schema": schema})
    assert res.status_code == 200, res.text
    return read(lab)


def old(f: dict) -> dict:
    """A field as a schema from before slice 1 has it: no standard rules, no `whose`, the old instruction of three values."""
    out = {**f, "rules": [r for r in f["rules"] if not r["rule_id"].startswith("std_")], "during_extraction": [], "whose": None, "value_kind": None}
    if f["field_id"].endswith("_capacity"):
        out["extraction_instructions"] = OLD_CAPACITY
    return out


OLD_CAPACITY = standard_rules.OLD_INSTRUCTION["capacity"]


def test_an_old_schema_misses_rules_until_they_are_added_and_nothing_changes_on_its_own(lab):  # AC-14, AC-15
    view = save(lab, read(lab), old)
    assert standard(view) == {} and view["standard_missing"] == 5 and len(view["template_missing"]) == 56
    before = fields_of(view)
    again = put(lab, view, all={"backlog": False})  # a change of the draft adds no rule
    assert standard(again) == {} and again["standard_missing"] == 5
    view = put(lab, again, all={"backlog": True})
    assert fields_of(view)[f"{lab.tid}_{lab.m.activity_id}_backlog"]["rules"] == before[f"{lab.tid}_{lab.m.activity_id}_backlog"]["rules"]
    answer = post(lab)
    assert answer["added"] == 5 and answer["draft"]["standard_missing"] == 0 and answer["draft"]["template_missing"] == []
    capacity = fields_of(answer["draft"])[f"{lab.tid}_{lab.m.activity_id}_capacity"]
    assert capacity["extraction_instructions"] != OLD_CAPACITY and capacity["whose"] == "part"
    version = answer["draft"]["schema"]["version"]
    second = post(lab)
    assert second["added"] == 0 and second["draft"]["schema"]["version"] == version and second["draft"]["choice_version"] == answer["draft"]["choice_version"]
    approve(lab, second["draft"])


def test_a_standard_rule_leaves_with_its_value_and_comes_back_with_the_call(lab):  # AC-16
    view = put(lab, read(lab), all={STAGE: False})
    assert not [r for rules in standard(view).values() for r in rules if "market_" in r]
    assert view["standard_missing"] == 0
    view = put(lab, view, all={STAGE: True})
    assert view["standard_missing"] == 3 and not [r for rules in standard(view).values() for r in rules if "market_" in r]
    answer = post(lab)
    assert answer["added"] == 3 and answer["draft"]["standard_missing"] == 0
    assert len([r for rules in standard(answer["draft"]).values() for r in rules if "market_" in r]) == 6


def test_a_standard_rule_a_person_changed_keeps_its_value_on(lab):  # AC-17
    view = read(lab)
    m = lab.m.activity_id
    target = f"{lab.tid}_{m}_revenue_pct"

    def touch(f: dict) -> dict:
        if f["field_id"] != target:
            return f
        return {**f, "rules": [{**r, "if_broken": "note"} if r["rule_id"].startswith("std_market_share") else r for r in f["rules"]]}

    view = save(lab, view, touch)
    detail = put(lab, view, 409, all={STAGE: False})["detail"]
    assert detail.startswith("“") and "is used in a rule of" in detail
    assert read(lab)["schema"]["fields"] == view["schema"]["fields"]


def test_a_limit_a_person_set_stays_and_a_third_activity_gets_its_rules(lab):  # AC-18
    view = save(lab, read(lab), old)
    target = f"{lab.tid}_{lab.m.activity_id}_revenue_pct"
    view = save(lab, view, lambda f: {**f, "check_config": {**f["check_config"], "max_value": 90}} if f["field_id"] == target else f)
    answer = post(lab)["draft"]
    assert fields_of(answer)[target]["check_config"]["max_value"] == 90
    approve(lab, answer)
    lab.model = _Model([*BOXES, ProposedBox(kind="activity", name="Hydrogen storage", definition="Stores it.", why="Asked for.")])
    v2 = lab.propose(lab.call("POST", f"{at(lab.state)}/versions", {"instruction": "Add storage"}, 201))
    for name in (*APPROVE, "Hydrogen storage"):
        lab.decide(v2, name, "approve")
    lab.call("POST", f"{at(v2)}/submit")
    lab.user = BEN
    v2 = lab.judge(v2, "approve")
    lab.user = ANA
    draft = lab.call("GET", f"{at(v2)}/schema-draft")
    assert draft["standard_missing"] > 0
    added = lab.call("POST", f"{at(v2)}/schema-draft/standard-rules", None, 200)["draft"]
    third = lab.taxonomies.get(lab.tid, 2).theme.activities[-1]
    parts = [r for f in added["schema"]["fields"] for r in f["rules"] if r["rule_id"] == f"std_revenue_pct_sum_{third.activity_id}"]
    assert len(parts) == 1 and added["standard_missing"] == 0
    assert fields_of(added)[target]["check_config"]["max_value"] == 90


def test_a_schema_copied_from_another_has_its_own_rules_and_a_viewer_adds_none(lab):  # AC-28, AC-29
    other = SchemaRegistry(lab.dsn).save(build_taxonomy_schema(lab.taxonomies.get(lab.tid, 1)).model_copy(update={"schema_id": "sch_key_financials", "name": "Key financials"}))
    SchemaRegistry(lab.dsn).release(other.schema_id, other.version)
    copied = put(lab, read(lab), source="schema", schema_id=other.schema_id, version=other.version)
    assert copied["standard_missing"] == 0
    assert post(lab, 409)["detail"] == "The values come from another schema. It has its own rules."
    lab.user = Principal(user_id="vi", name="Vi", role="viewer")
    assert post(lab, 403)
    lab.user = ANA


def test_a_rule_of_a_person_with_the_prefix_of_ours_is_not_a_standard_rule():
    rule = FormulaRule(rule_id="std_mine_a1", kind="formula", test=parse("1 = 1", []))
    assert not standard_rules.is_standard(rule) and standard_rules.name_of(rule) is None
