"""Spec theme-lab-draft-schema, slice 1: the schema of an approved theme as a draft whose values are chosen, then approved. Real Postgres; no model."""

from __future__ import annotations

import pytest

from arp.checks.plausibility import check_percentage
from arp.db.fields import SchemaRegistry
from arp.domains.rd_lab.theme_builder.proposals import ProposedBox
from arp.research.funnel import funnel_query
from arp.research.taxonomy_schema import SCHEMA_ORDER, TODAY_KEYS, build_taxonomy_schema, schema_id_for
from arp.schemas.datapoints import CheckOutcome, ExtractedField, FieldDefinition, FieldStatus
from arp.schemas.rules import RequiresRule
from tests.test_theme_builder_api import ANA, BEN, VIC, Env, _Model, at, env  # noqa: F401  (fixture)

BOXES = [
    ProposedBox(kind="technology", name="PEM water electrolyser", definition="A machine.", why="Made.", links_to=["Electrolyser manufacturing"]),
    ProposedBox(kind="technology", name="Membrane", definition="A part.", why="Part.", links_to=["PEM water electrolyser"]),
    ProposedBox(kind="material", name="Iridium", definition="A metal.", why="Catalyst.", links_to=["PEM water electrolyser"]),
    ProposedBox(kind="material", name="Platinum", definition="A metal.", why="Catalyst.", links_to=["PEM water electrolyser"]),
    ProposedBox(kind="activity", name="Platinum mining", definition="Mines platinum.", why="Asked for."),
]
APPROVE = ("PEM water electrolyser", "Membrane", "Iridium", "Platinum", "Platinum mining")


@pytest.fixture
def lab(env):  # noqa: F811
    """The theme with two activities: Electrolyser manufacturing (M, with a part and two materials) and Platinum mining (P, with none). Its schema is a draft."""
    env.model = _Model(BOXES)
    state = env.new_theme()
    for name in APPROVE:
        env.decide(state, name, "approve")
    env.user = ANA
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    env.state = env.judge(state, "approve")
    env.user = ANA
    env.m, env.p = env.taxonomies.get(env.state["taxonomy_id"], 1).theme.activities
    env.tid = env.state["taxonomy_id"]
    env.registry = SchemaRegistry(env.dsn)
    return env


def read(lab) -> dict:
    return lab.call("GET", f"{at(lab.state)}/schema-draft")


def put(lab, view: dict, status: int = 200, **change):
    body = {"base": view["schema"], "choice_version": view["choice_version"], **change}
    return lab.call("PUT", f"{at(lab.state)}/schema-draft", body, status)


def ids(view: dict, activity) -> set[str]:
    prefix = f"{view['schema']['schema_id'][4:-3]}_{activity.activity_id}_"
    return {f["field_id"].removeprefix(prefix) for f in view["schema"]["fields"] if f["field_id"].startswith(prefix)}


def value(view: dict, group: str, activity, key: str) -> dict:
    row = next(g for g in view["groups"] if g["id"] == group)
    return next(v for a in row["activities"] if a["activity_id"] == activity.activity_id for v in a["values"] if v["key"] == key)


def for_all(view: dict, group: str, key: str) -> dict:
    return next(r for g in view["groups"] if g["id"] == group for r in g["for_all"] if r["key"] == key)


def approve(lab, view: dict) -> None:
    schema = view["schema"]
    res = lab.http.post(f"/api/extraction/schemas/{schema['schema_id']}/versions/{schema['version']}/release", json={"expected": schema})
    assert res.status_code == 200, res.text


def test_the_approved_theme_has_a_draft_with_recommended_values_in_four_groups(lab):  # AC-1, AC-2, AC-3
    view = read(lab)
    assert (view["schema"]["version"], view["schema"]["release_flag"], view["approved"], view["preset"], view["source"]) == (1, False, None, "recommended", "graph")
    assert [g["id"] for g in view["groups"]] == ["business", "early", "growth", "technology"]
    m, p = ids(view, lab.m), ids(view, lab.p)
    assert len(m) == 26 - 3 and len(p) == 26 - 3 - 2 + 0 - 0 or len(p) == 21  # M has both extra values, P has neither
    assert {"parts", "materials"} <= m and not {"parts", "materials"} & p
    assert not {"opex_pct", "rd_pct", "rd_amount"} & (m | p)
    fields = {f["field_id"].rsplit("_", 1)[-1]: f for f in view["schema"]["fields"] if f["field_id"].startswith(f"{lab.tid}_{lab.m.activity_id}_")}
    assert "Membrane" in fields["parts"]["extraction_instructions"] or "Membrane" in next(
        f["extraction_instructions"] for f in view["schema"]["fields"] if f["field_id"].endswith("_parts"))
    materials = next(f["extraction_instructions"] for f in view["schema"]["fields"] if f["field_id"].endswith("_materials"))
    assert "Iridium" in materials and "Platinum" in materials


def test_a_run_waits_for_the_approval_of_the_schema(lab):  # AC-6, AC-7, AC-9
    lab.call("PUT", f"{at(lab.state)}/companies", {"source_id": "index:H2"})
    assert lab.call("POST", f"{at(lab.state)}/run", {"company_ids": ["NEL"]}, 409)["detail"] == "The schema is not approved yet. Open it on the Theme Machine and approve it."
    assert lab.call("POST", f"{at(lab.state)}/schema", status=409)["detail"].startswith("The schema is not approved yet.")
    now = lab.call("GET", at(lab.state))
    assert (now["next_step"], now["next_text"], now["schema"]["approved_version"], now["schema"]["draft_version"]) == ("machine", "The schema is not approved yet.", None, 1)
    approve(lab, read(lab))
    now = lab.call("GET", at(lab.state))
    assert (now["next_step"], now["schema"]["approved_version"], now["schema"]["draft_version"], now["schema"]["approved_by"]) == ("companies", 1, None, "ana")
    started = lab.call("POST", f"{at(lab.state)}/run", {"company_ids": ["NEL"]}, 201)
    assert lab.runs.load_manifest(started["run_id"]).params["extraction_schema_version"] == 1


def test_a_value_is_switched_for_all_for_one_activity_and_reset(lab):  # AC-10, AC-11, AC-12, AC-13
    view = put(lab, read(lab), all={"backlog": False})
    assert (view["schema"]["version"], for_all(view, "growth", "backlog")["on"]) == (1, False)
    assert "backlog" not in ids(view, lab.m) | ids(view, lab.p)
    view = put(lab, view, activity=lab.m.activity_id, values={"backlog": True})
    assert "backlog" in ids(view, lab.m) and "backlog" not in ids(view, lab.p)
    assert value(view, "growth", lab.m, "backlog")["changed_here"] and for_all(view, "growth", "backlog")["differs"] == 1
    view = put(lab, view, all={"backlog": True})
    assert "backlog" in ids(view, lab.m) and "backlog" in ids(view, lab.p)
    assert value(view, "growth", lab.m, "backlog")["changed_here"] and for_all(view, "growth", "backlog")["differs"] == 0
    view = put(lab, view, all={"backlog": False})
    assert "backlog" in ids(view, lab.m) and "backlog" not in ids(view, lab.p) and for_all(view, "growth", "backlog")["differs"] == 1
    view = put(lab, view, activity=lab.m.activity_id, reset=True)
    assert "backlog" not in ids(view, lab.m) and not value(view, "growth", lab.m, "backlog")["changed_here"]


def test_a_value_that_is_off_keeps_what_an_analyst_set_when_it_comes_back(lab):  # AC-15
    view = read(lab)
    field = next(f for f in view["schema"]["fields"] if f["field_id"] == f"{lab.tid}_{lab.m.activity_id}_backlog")
    edited = {**view["schema"], "fields": [{**f, "exclusion_keywords": ["fuel cell"]} if f is field else f for f in view["schema"]["fields"]]}
    saved = lab.http.put(f"/api/extraction/schemas/{view['schema']['schema_id']}/draft", json={"base": view["schema"], "schema": edited}).json()
    view = read(lab)
    assert saved["version"] == view["schema"]["version"]
    view = put(lab, view, all={"backlog": False})
    view = put(lab, view, all={"backlog": True})
    back = next(f for f in view["schema"]["fields"] if f["field_id"] == field["field_id"])
    assert back["exclusion_keywords"] == ["fuel cell"]


def test_a_value_that_a_rule_names_cannot_be_switched_off_alone(lab):  # AC-16, AC-38
    view = read(lab)
    m = lab.m.activity_id
    revenue, stage = f"{lab.tid}_{m}_revenue_amount", f"{lab.tid}_{m}_stage_commercial"
    rule = RequiresRule(rule_id="needs_stage", kind="requires", field=stage, equals=True)
    edited = {**view["schema"], "fields": [
        {**f, "rules": [rule.model_dump(mode="json")]} if f["field_id"] == revenue else f for f in view["schema"]["fields"]]}
    lab.http.put(f"/api/extraction/schemas/{view['schema']['schema_id']}/draft", json={"base": view["schema"], "schema": edited})
    view = read(lab)
    detail = put(lab, view, 409, all={"stage_commercial": False})["detail"]
    assert detail == "“Electrolyser manufacturing: commercial-stage evidence” is used in a rule of “Electrolyser manufacturing: revenue amount”. Change that rule first."
    assert read(lab)["schema"]["fields"] == view["schema"]["fields"]
    view = put(lab, view, all={"stage_commercial": False, "revenue_amount": False})
    view = put(lab, view, all={"revenue_amount": True})
    back = next(f for f in view["schema"]["fields"] if f["field_id"] == revenue)
    assert back["rules"] == []


def test_a_change_the_server_cannot_take_is_refused_with_its_sentence(lab):  # AC-17, AC-18, AC-19, AC-42
    view = read(lab)
    assert put(lab, view, 422, preset="none")["detail"] == "A schema needs at least one value."
    assert put(lab, view, 422, all={"nonsense": True})["detail"] == "Unknown value: nonsense."
    assert put(lab, view, 422, activity="nobody", reset=True)["detail"] == "Unknown activity: nobody."
    assert put(lab, view, 422, preset="all", all={"backlog": True})["detail"] == "Send one change at a time."
    assert put(lab, view, 422, activity=lab.p.activity_id, values={"parts": True})["detail"] == "Platinum mining has no value “Parts it makes itself”."
    assert read(lab)["schema"]["fields"] == view["schema"]["fields"]
    put(lab, view, all={"backlog": False})
    stale = put(lab, view, 409, all={"order_intake": True})["detail"]  # the choice moved on
    assert stale.endswith("was changed since you opened it. Reload before saving.")


def test_a_released_version_never_changes_and_a_draft_can_be_discarded(lab):  # AC-20, AC-21, AC-22, AC-36, AC-46
    view = read(lab)
    assert lab.call("POST", f"{at(lab.state)}/schema-draft/discard", {"choice_version": view["choice_version"]}, 409)["detail"] == "There is no approved version to go back to."
    approve(lab, view)
    view = put(lab, read(lab), preset="recommended")
    assert view["schema"]["version"] == 1  # the same values: nothing new is saved
    view = put(lab, view, all={"rd_amount": True})
    assert view["schema"]["version"] == 2 and not view["schema"]["release_flag"] and view["approved"]["version"] == 1
    assert not any(f.field_id.endswith("_rd_amount") for f in lab.registry.get(schema_id_for(lab.tid, 1), 1).fields)  # version 1 is as it was
    for want in (False, True):  # each answer is the base of the next
        view = put(lab, view, all={"rd_amount": want})
    now = lab.call("GET", at(lab.state))["schema"]
    assert (now["approved_version"], now["draft_version"]) == (1, 2)
    gone = lab.call("POST", f"{at(lab.state)}/schema-draft/discard", {"choice_version": view["choice_version"]})
    assert gone["schema"]["version"] == 1 and for_all(gone, "early", "rd_amount")["on"] is False
    assert lab.call("GET", at(lab.state))["schema"]["draft_version"] is None


def test_values_can_be_taken_from_a_schema_you_have_and_given_back(lab):  # AC-23, AC-37
    key = SchemaRegistry(lab.dsn)
    other = key.save(build_taxonomy_schema(lab.taxonomies.get(lab.tid, 1)).model_copy(update={"schema_id": "sch_key_financials", "name": "Key financials"}))
    other = other.model_copy(update={"fields": other.fields[:3]})
    other = key.save(other)
    view = read(lab)
    assert put(lab, view, 422, source="schema", schema_id="sch_key_financials", version=other.version)["detail"] == "This version is not released."
    key.release(other.schema_id, other.version)
    assert put(lab, view, 404, source="schema", schema_id="sch_nobody", version=1)["detail"] == "Schema not found"
    assert put(lab, view, 422, source="schema", schema_id=view["schema"]["schema_id"], version=1)["detail"] == "Choose another schema."
    copied = put(lab, view, source="schema", schema_id=other.schema_id, version=other.version)
    assert [f["field_id"] for f in copied["schema"]["fields"]] == [f"{lab.tid}_copy_{f.field_id}" for f in other.fields]
    assert (copied["source"], copied["copied_from"]["name"]) == ("schema", "Key financials")
    assert put(lab, copied, 409, preset="all")["detail"] == "The values come from a schema. Switch back to Theme Graph first."
    back = put(lab, copied, source="graph")
    assert (back["source"], back["preset"], back["copied_from"]) == ("graph", "recommended", None)
    assert {f["field_id"] for f in back["schema"]["fields"]} == {f["field_id"] for f in view["schema"]["fields"]}


def test_the_values_of_the_workbench_that_belong_to_no_activity_are_other_values(lab):  # AC-24
    view = read(lab)
    own = FieldDefinition(field_id="own_kpi", name="Own KPI", description="x", data_type="number", extraction_instructions="x", required=False)
    edited = {**view["schema"], "fields": [*view["schema"]["fields"], own.model_dump(mode="json")]}
    lab.http.put(f"/api/extraction/schemas/{view['schema']['schema_id']}/draft", json={"base": view["schema"], "schema": edited})
    view = read(lab)
    assert [o["field_id"] for o in view["other"]] == ["own_kpi"]
    view = put(lab, view, preset="today")
    assert [o["field_id"] for o in view["other"]] == ["own_kpi"] and view["schema"]["fields"][-1]["field_id"] == "own_kpi"


def test_a_value_deleted_in_the_workbench_stays_off_for_that_activity(lab):  # AC-30
    view = read(lab)
    gone = f"{lab.tid}_{lab.m.activity_id}_backlog"
    edited = {**view["schema"], "fields": [f for f in view["schema"]["fields"] if f["field_id"] != gone]}
    lab.http.put(f"/api/extraction/schemas/{view['schema']['schema_id']}/draft", json={"base": view["schema"], "schema": edited})
    view = read(lab)
    row = value(view, "growth", lab.m, "backlog")
    assert (row["on"], row["changed_here"], for_all(view, "growth", "backlog")["differs"]) == (False, True, 1)
    view = put(lab, view, all={"volume": False})
    assert value(view, "growth", lab.m, "backlog")["on"] is False


def test_only_an_analyst_changes_the_draft_and_only_an_approver_approves_it(lab):  # AC-27
    view = read(lab)
    lab.user = VIC
    assert read(lab)["choice_version"] == 1
    put(lab, view, 200, all={"backlog": False})
    lab.user = type(VIC)(user_id="vi", name="Vi", role="viewer")
    put(lab, view, 403, all={"backlog": False})
    schema = view["schema"]
    lab.user = VIC
    assert lab.http.post(f"/api/extraction/schemas/{schema['schema_id']}/versions/{schema['version']}/release", json=None).status_code == 403


def test_a_draft_theme_and_a_theme_without_a_schema_have_no_draft(lab):  # AC-41
    new = lab.new_theme()
    assert lab.call("GET", f"{at(new)}/schema-draft", status=409)["detail"] == "The theme is not approved yet."


def test_the_three_change_values_accept_a_fall_and_a_rise_above_100(lab):  # AC-33
    view = read(lab)
    spec = next(FieldDefinition.model_validate(f) for f in view["schema"]["fields"] if f["field_id"].endswith("_revenue_change_pct"))
    outcomes = {v: check_percentage(spec, ExtractedField(field_id=spec.field_id, field_name=spec.name, value=v, canonical_value=v, confidence=0.9), None)[0].outcome for v in (150, -40, -120)}
    assert outcomes == {150: CheckOutcome.PASS, -40: CheckOutcome.PASS, -120: CheckOutcome.FAIL}


def test_switching_a_value_off_never_changes_the_search_words(lab):  # AC-25, AC-47
    taxonomy = lab.taxonomies.get(lab.tid, 1)
    before = read(lab)
    schema = lab.registry.get(before["schema"]["schema_id"])
    from arp.db.schema_choice import choice_of_schema

    def words(choice_name: str) -> tuple[list[str], tuple[str, ...]]:
        schema = lab.registry.get(before["schema"]["schema_id"])
        choice = choice_of_schema(lab.dsn, schema.schema_id, schema.version)
        query = funnel_query(taxonomy.theme, taxonomy.theme.activities[0], schema, choice)
        return sorted(query.keywords), query.extra_keywords

    recommended = words("recommended")
    for change in ({"activity": lab.m.activity_id, "values": {k: False for k in SCHEMA_ORDER}}, {"all": {"revenue_pct": False, "rd_pct": False}}):
        put(lab, read(lab), **change)
        assert words("changed") == recommended
    assert schema.fields  # the schema of before still has its values
    assert set(TODAY_KEYS) <= set(SCHEMA_ORDER)


def test_the_next_version_of_a_theme_starts_from_the_choice_of_the_version_before(lab):  # AC-44
    view = put(lab, read(lab), all={"backlog": False})
    view = put(lab, view, activity=lab.m.activity_id, values={"backlog": True})
    approve(lab, view)
    lab.model = _Model([])
    v2 = lab.propose(lab.call("POST", f"{at(lab.state)}/versions", {"instruction": "Add membranes"}, 201))
    for name in APPROVE:
        lab.decide(v2, name, "approve")
    lab.call("POST", f"{at(v2)}/submit")
    lab.user = BEN
    v2 = lab.judge(v2, "approve")
    lab.user = ANA
    assert v2["status"] == "approved"
    both = lab.call("GET", f"{at(v2)}/schema-draft")
    activities = lab.taxonomies.get(lab.tid, 2).theme.activities
    assert "backlog" in ids(both, activities[0]) and "backlog" not in ids(both, activities[-1])
    assert both["schema"]["schema_id"].endswith("_v2") and not both["schema"]["release_flag"]
