"""Spec theme-lab-draft-schema, slice 1: the schema of an approved theme as a draft whose values are chosen, then approved. Real Postgres; no model."""

from __future__ import annotations

import hashlib
import json
import random

import pytest

from arp.checks.plausibility import check_percentage, check_range
from arp.db.fields import SchemaRegistry
from arp.db.schema_choice import ChoiceStore, SchemaChoice
from arp.domains.rd_lab.theme_builder.proposals import ProposedBox
from arp.research.funnel import funnel_query
from arp.research.taxonomy_schema import (
    SCHEMA_ORDER,
    TODAY_KEYS,
    ActivityFacts,
    build_taxonomy_schema,
    generated_field,
    keys_on,
    schema_id_for,
)
from arp.schemas.datapoints import CheckOutcome, DataPointSchema, ExtractedField, FieldDefinition
from arp.schemas.rules import RequiresRule
from arp.schemas.schema_template import open_entries
from arp.schemas.thematic import ActivityDefinition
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
    assert len(m) == 29 and len(p) == 27  # M has both graph values (parts, materials), P has neither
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
    assert (now["next_step"], now["schema"]["approved_version"], now["schema"]["draft_version"], now["schema"]["approved_by"]) == ("search", 1, None, "ana")  # an index is chosen, so the theme waits on the search (spec theme-lab-three-pages)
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
    assert lab.registry.get(schema_id_for(lab.tid, 1)).version == 1  # the unused draft is deleted, not only hidden
    assert "2" not in ChoiceStore(lab.dsn).get(lab.tid, 1).versions  # and its choice goes with it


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
    outcomes = {v: check_range(spec, ExtractedField(field_id=spec.field_id, field_name=spec.name, value=v, canonical_value=v, confidence=0.9), None)[0].outcome for v in (150, -40, -120)}  # a change has a range, not 0 to 100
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
    own = FieldDefinition(field_id="own_x", name="Own value", data_type="string", description="D.", extraction_instructions="Find it.", seed_keywords=["x", "y", "z"], whose="company")
    sid = view["schema"]["schema_id"]
    lab.http.put(f"/api/extraction/schemas/{sid}/draft", json={"base": view["schema"], "schema": {**view["schema"], "fields": [*view["schema"]["fields"], own.model_dump(mode="json")]}})
    approve(lab, read(lab))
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
    assert "own_x" in {f["field_id"] for f in both["schema"]["fields"]}  # an own value comes along


def test_the_values_of_today_are_what_build_taxonomy_schema_builds_without_a_choice(lab):  # AC-4
    taxonomy = lab.taxonomies.get(lab.tid, 1)
    old = build_taxonomy_schema(taxonomy)
    today = build_taxonomy_schema(taxonomy, choice=SchemaChoice(all={k: k in TODAY_KEYS for k in SCHEMA_ORDER}))
    assert [f.model_dump() for f in old.fields] == [f.model_dump() for f in today.fields]
    for a in (lab.m, lab.p):
        assert {f.field_id.removeprefix(f"{lab.tid}_{a.activity_id}_") for f in old.fields if f.field_id.startswith(f"{lab.tid}_{a.activity_id}_")} == set(TODAY_KEYS)
    view = put(lab, read(lab), preset="today")
    assert ids(view, lab.m) == ids(view, lab.p) == set(TODAY_KEYS)
    assert {f["field_id"]: f["extraction_instructions"] for f in view["schema"]["fields"]} == {f.field_id: f.extraction_instructions for f in old.fields}


def test_the_own_values_of_a_theme_are_in_its_first_draft(env):  # noqa: F811  # the review of 5d3a6901: the KPIs of the theme
    env.model = _Model(BOXES)
    state = env.new_theme()
    taxonomy = env.taxonomies.get(state["taxonomy_id"], 1)
    kpi = FieldDefinition(field_id="own_kpi", name="Own KPI", data_type="percentage", description="D.", extraction_instructions="Find it.", seed_keywords=["kpi"])
    env.taxonomies.replace_draft(taxonomy.taxonomy_id, 1, taxonomy.name, taxonomy.theme.model_copy(update={"kpis": [kpi]}))
    for name in APPROVE:
        env.decide(state, name, "approve")
    env.user = ANA
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    state = env.judge(state, "approve")
    assert "own_kpi" in {f["field_id"] for f in env.call("GET", f"{at(state)}/schema-draft")["schema"]["fields"]}


def _workbench(lab, view: dict, rng: random.Random, delete: bool) -> dict:
    schema = view["schema"]
    field = rng.choice(schema["fields"])
    fields = [f for f in schema["fields"] if f["field_id"] != field["field_id"]] if delete else [{**f, "exclusion_keywords": ["x"]} if f is field else f for f in schema["fields"]]
    lab.http.put(f"/api/extraction/schemas/{schema['schema_id']}/draft", json={"base": schema, "schema": {**schema, "fields": fields}})
    return read(lab)


def _try(lab, view: dict, **change) -> dict:
    """The change; a refusal ("A schema needs at least one value.", a rule that names a value) leaves the view as it was."""
    body = {"base": view["schema"], "choice_version": view["choice_version"], **change}
    res = lab.http.put(f"/api/theme-builder{at(lab.state)}/schema-draft", json=body)
    assert res.status_code in (200, 409, 422), res.text
    return res.json() if res.status_code == 200 else view


def _one_step(lab, view: dict, rng: random.Random, released: dict) -> tuple[str, dict]:
    """One random change, as the window or the Workbench would make it; the answer is the view after it."""
    schema = view["schema"]
    what = rng.choice(["all", "activity", "reset", "preset", "workbench_edit", "workbench_delete", "approve", "discard"])
    key = rng.choice(["backlog", "volume", "margin_change", "process", "order_intake", "rd_amount"])
    activity = rng.choice([lab.m, lab.p]).activity_id
    if what == "all":
        return what, _try(lab, view, all={key: rng.random() < 0.5})
    if what == "activity":
        return what, _try(lab, view, activity=activity, values={key: rng.random() < 0.5})
    if what == "reset":
        return what, _try(lab, view, activity=activity, reset=True)
    if what == "preset":
        return what, _try(lab, view, preset=rng.choice(["recommended", "today", "all", "none"]))
    if what.startswith("workbench"):
        return what, _workbench(lab, view, rng, delete=what.endswith("delete"))
    if what == "approve" and not schema["release_flag"]:
        approve(lab, view)
        released[schema["version"]] = lab.registry.get(schema["schema_id"], schema["version"]).model_dump()
    elif what == "discard":
        lab.http.post(f"/api/theme-builder/themes/{lab.tid}/1/schema-draft/discard", json={"choice_version": view["choice_version"]})
    return what, read(lab)


def test_any_order_of_changes_leaves_exactly_the_values_that_are_on_in_the_newest_version(lab):  # AC-28
    rng = random.Random(28)
    released: dict[int, dict] = {}
    view = read(lab)
    for step in range(60):
        before = view
        what, view = _one_step(lab, view, rng, released)
        refused = view is before  # a refusal (the last value, a rule) changes nothing, so a field that the Workbench deleted stays deleted
        for a in (lab.m, lab.p):  # the schema and what the screen says is on agree, in every group
            for group in view["groups"]:
                for row in next(x for x in group["activities"] if x["activity_id"] == a.activity_id)["values"]:
                    assert row["on"] == (row["key"] in ids(view, a)), (step, what, a.activity_id, row["key"])
        for version, was in released.items():  # no released version has changed
            assert lab.registry.get(view["schema"]["schema_id"], version).model_dump() == was, (step, what, version)
        doc = ChoiceStore(lab.dsn).get(lab.tid, 1)
        choice = doc.choice_for(view["schema"]["version"]) if doc else None
        if choice is not None and choice.source == "graph" and not refused and what in ("all", "activity", "reset", "preset"):  # what the choice says is what the schema has
            for a in (lab.m, lab.p):
                assert ids(view, a) == {k for k in keys_on(choice, a.activity_id) if a is lab.m or k not in ("parts", "materials")}, (step, what)


# --- spec theme-lab-schema-rules, slice 1: the values filled to the template -----------------------------------------------------


def _fields_of(view: dict, activity) -> dict[str, dict]:
    prefix = f"{view['schema']['schema_id'][4:-3]}_{activity.activity_id}_"
    return {f["field_id"].removeprefix(prefix): f for f in view["schema"]["fields"] if f["field_id"].startswith(prefix)}


def test_a_fresh_schema_has_every_entry_of_the_template(lab):  # AC-1, AC-2, AC-3
    view = read(lab)
    assert view["template_missing"] == []
    assert view["schema"]["fields"] and all(open_entries(FieldDefinition.model_validate(f)) == [] for f in view["schema"]["fields"])
    for activity in (lab.m, lab.p):
        fields = _fields_of(view, activity)
        for f in fields.values():
            assert f["whose"] == "part" and f["group"] == activity.name[:60] and activity.name in f["part"] and f["part_words"] and f["does_not_count"]
            assert len(f["seed_keywords"]) >= 3
            if f["data_type"] in ("number", "currency_amount", "percentage"):
                assert f["value_kind"] and (f["check_config"].get("non_negative") or "min_value" in f["check_config"]), f["field_id"]
        kinds = {k: f["value_kind"] for k, f in fields.items() if f.get("value_kind")}
        assert {k for k, v in kinds.items() if v == "target"} == {"capacity_planned", "capex_planned", "revenue_target"}
        assert {k for k, v in kinds.items() if v == "change"} == {"revenue_change_pct", "capacity_change_pct", "volume_change_pct", "backlog_change_pct", "capex_change_pct", "margin_change"}
        assert kinds["capacity"] == "actual"
        for key in ("revenue_amount", "backlog", "order_intake", "capacity", "capacity_planned", "volume", "capex_amount", "capex_planned", "revenue_target"):
            assert fields[key]["check_config"]["non_negative"], key
        assert (fields["revenue_pct"]["check_config"]["min_value"], fields["revenue_pct"]["check_config"]["max_value"]) == (0, 100)
        assert fields["capacity_planned"]["check_config"].get("prior_change_max") is None and fields["capacity"]["check_config"]["prior_change_max"] == 0.5
    assert (len(_fields_of(view, lab.m)), len(_fields_of(view, lab.p))) == (29, 27)
    assert view["groups"][0]["activities"][0]["values"][0]["key"] == "revenue_pct"
    assert "capacity_planned" in {v["key"] for g in view["groups"] for v in g["activities"][0]["values"]}


def test_an_activity_with_one_search_word_still_gets_a_schema_that_is_filled(lab):  # AC-4
    taxonomy = lab.taxonomies.get(lab.tid, 1)
    thin = taxonomy.theme.activities[0].model_copy(update={"seed_keywords": ["electrolyser"], "out_of_scope_description": ""})
    thin_taxonomy = taxonomy.model_copy(update={"theme": taxonomy.theme.model_copy(update={"activities": [thin]})})
    schema = build_taxonomy_schema(thin_taxonomy)
    assert len(schema.fields) == 16 and all(open_entries(f) == [] for f in schema.fields)
    assert {f.does_not_count for f in schema.fields} == {"The company as a whole, and other businesses."}
    assert all(f.unit_as_printed for f in schema.fields if f.field_id.endswith(("_capacity", "_volume", "_margin_change")))


def test_a_margin_change_of_two_and_a_half_points_is_read_as_clear(lab):  # AC-5
    taxonomy = lab.taxonomies.get(lab.tid, 1)
    spec = generated_field(taxonomy.theme.activities[0], lab.tid, 1, "margin_change")
    read = ExtractedField(field_id=spec.field_id, field_name=spec.name, value=2.5, canonical_value=2.5, confidence=0.9)
    assert [check(spec, read, None)[0].outcome for check in (check_range, check_percentage)] == [CheckOutcome.PASS, CheckOutcome.NOT_APPLICABLE]


def test_a_stored_field_without_the_template_keys_keeps_its_content():  # AC-6
    old = {"field_id": "f1", "name": "Revenue", "description": "D.", "data_type": "currency_amount", "extraction_instructions": "Find it.", "seed_keywords": ["revenue"]}
    again = FieldDefinition.model_validate(old).model_dump()
    assert all(key not in again for key in ("group", "whose", "part", "part_words", "value_kind", "measured_against", "does_not_count", "unit_as_printed"))
    stored = [
        old, {"field_id": "f2", "name": "Share", "description": "S.", "data_type": "percentage", "extraction_instructions": "Find it.", "seed_keywords": ["share"], "check_config": {"min_value": 0, "max_value": 100}},
    ]
    dump = json.dumps([FieldDefinition.model_validate(f).model_dump(mode="json") for f in stored], sort_keys=True)
    assert hashlib.sha256(dump.encode()).hexdigest() == "2fa029e1c2c8f61bdc30fd35258660a03095cc33543bd8b29b90ad60937157e9"  # the same dump made by main 0a15a77c8


@pytest.mark.parametrize("words", [["hydrogen"], ["Hydrogen"], []])
def test_every_value_is_filled_whatever_the_search_words_are(words):  # AC-4
    activity = ActivityDefinition(activity_id="act", name="Hydrogen", in_scope_description="", out_of_scope_description=" ", seed_keywords=words)
    facts = ActivityFacts(parts=("stack",), materials=("iridium",))
    assert {k: found for k in SCHEMA_ORDER if (found := open_entries(generated_field(activity, "tax", 1, k, facts)))} == {}


def test_the_template_says_what_a_value_is_measured_against_and_what_does_not_count():
    activity = ActivityDefinition(activity_id="act", name="Hydrogen" * 10, in_scope_description="", out_of_scope_description="Grey hydrogen.", seed_keywords=[])
    fields = {k: generated_field(activity, "tax", 1, k) for k in SCHEMA_ORDER if k not in ("parts", "materials")}
    against = {k: f.measured_against for k, f in fields.items() if f.measured_against}
    changes = ("revenue_change_pct", "capacity_change_pct", "volume_change_pct", "backlog_change_pct", "capex_change_pct", "margin_change")
    assert against == {"revenue_pct": "total revenue", "rd_pct": "total revenue", "capex_pct": "total capital expenditure",
                       "opex_pct": "total operating expenditure", **dict.fromkeys(changes, "the year before")}
    assert {(f.does_not_count, f.group, tuple(f.part_words)) for f in fields.values()} == {("Grey hydrogen.", activity.name[:60], (activity.name,))}
    margin = fields["margin_change"].check_config
    assert (margin.min_value, margin.max_value) == (-100, 100)
    for key, words in {"capacity_planned": "installed already does not count", "capex_planned": "happened already does not count", "rd_pct": "a company-wide R&D % is not this value"}.items():
        assert words in fields[key].extraction_instructions, key


def test_the_words_added_for_reading_a_share_do_not_change_what_the_search_reads():
    activity = ActivityDefinition(activity_id="act", name="Hydrogen", in_scope_description="", out_of_scope_description="", seed_keywords=["hydrogen"])
    schema = DataPointSchema(schema_id="sch_tax_v1", name="S", fields=[generated_field(activity, "tax", 1, k) for k in TODAY_KEYS])
    before = ["hydrogen", "revenue", "capex", "opex", "research and development", "R&D"]
    for query in (funnel_query(None, activity), funnel_query(None, activity, schema), funnel_query(None, activity, schema, SchemaChoice(all=dict.fromkeys(TODAY_KEYS, True)))):
        assert query.keywords[:6] == before and not {"share of revenue", "% of sales"} & set(query.keywords)


def test_a_value_taken_over_by_a_new_version_has_the_words_of_the_activity_now_and_keeps_what_a_person_added(lab):  # theme-lab-known-data AC-48
    from arp.domains.rd_lab.theme_builder.schema_draft import Theme, assemble

    def theme(words: list[str]) -> Theme:
        taxonomy = lab.taxonomies.get(lab.tid, 1).model_copy(deep=True)
        taxonomy.theme.activities[0].seed_keywords = words
        return Theme(taxonomy)

    old, new = theme(["robot"]), theme(["cobot"])
    choice = SchemaChoice(all=dict.fromkeys(SCHEMA_ORDER, False) | {"revenue_pct": True})
    stored = old.generate(old.activities[0], "revenue_pct")
    by_hand = stored.model_copy(update={"seed_keywords": [*stored.seed_keywords, "cobot arm"]})
    [taken, *_], _ = assemble(new, choice, [by_hand])
    assert "robot" not in taken.seed_keywords and "robot" not in taken.part_words
    assert "cobot" in taken.seed_keywords and "cobot" in taken.part_words and "cobot arm" in taken.seed_keywords
    [same, *_], _ = assemble(old, choice, [by_hand])
    assert same == by_hand  # the same words: nothing is touched
