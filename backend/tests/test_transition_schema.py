"""The transition schema (spec nine-fact-schemas, slice 3): its fields, who is asked, and a list that keeps every printed target."""

from __future__ import annotations

from arp.extraction import checked_group, pipeline
from arp.planning.applicability import not_applicable_reason
from arp.presets.registry import PRESETS
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import FieldStatus
from tests.test_object_types import _document, _fact, _object, _page, _run, _script

SCHEMA = PRESETS["sch_transition"]()
FIELDS = {f.field_id: f for f in SCHEMA.fields}
NEW_FOSSIL = {"tr_new_coal_plant", "tr_new_blast_furnace", "tr_new_oil_gas", "tr_new_oil_gas_year"}
RND = {"tc_rnd_total", "tr_green_rnd", "tr_green_rnd_share"}


def test_it_holds_67_fields_with_three_lists():  # AC-13
    assert (SCHEMA.name, len(SCHEMA.fields)) == ("Transition", 67)
    assert [(t.type_id, t.dated, t.doc_types, sum(f.object_type == t.type_id for f in SCHEMA.fields)) for t in SCHEMA.object_types] == [
        ("climate_goal", False, [], 8), ("transition_action", False, [], 6), ("phase_out", False, [], 3)]
    assert all(4 <= len(t.search_queries) <= 8 for t in SCHEMA.object_types)


def test_a_field_another_schema_holds_is_the_same_there():  # AC-29
    for preset in ("sch_green_lowcarbon", "sch_transition_numbers", "sch_transition_capex", "sch_transition_plan_actions", "sch_transition_delivery_kpis"):
        shared = [f for f in PRESETS[preset]().fields if f.field_id in FIELDS]
        assert shared and all(FIELDS[f.field_id] == f for f in shared), preset


def test_the_older_fields_keep_the_version_they_had_before_this_schema():  # AC-36
    before = {2: ["tc_alt_fuel_share_pct", "tc_nh3_electrolytic_pct", "tc_meoh_electrolytic_pct", "tc_electrolysis_lc_power_pct", "tc_ccs_capex_share_pct",
                  "tc_zev_sales_share_pct", "tc_fleet_lc_share_pct", "tc_saf_share_pct", "tc_ship_lc_fuel_share_pct"],
              3: ["tp_h_scope1_emissions", "tp_h_scope3_emissions", "tn_assurance", "ta_operates_eu", "ta_operates_us", "ta_operates_cn",
                  "ta_assumed_carbon_price", "ta_assumed_h2_cost"],
              4: ["tc_capex_total_planned"], 5: ["tc_rnd_total"]}
    assert {version: [i for i in ids if FIELDS[i].version == version] for version, ids in before.items()} == before


def _asked(isic: str) -> set[str]:
    company = CompanyRef(company_id="c", name="Fixture plc", isic_code=isic)
    return {i for i, f in FIELDS.items() if not_applicable_reason(f, company) is None}


def test_who_is_asked_about_new_plants_and_research():  # AC-14
    steel, hotel = _asked("2410"), _asked("5510")
    assert steel & NEW_FOSSIL == {"tr_new_blast_furnace"} and steel >= RND
    assert not hotel & (NEW_FOSSIL | RND)
    assert hotel >= {"tr_green_capex_planned", "tr_board_body", "cg_target_year", "act_status", "po_year"}


NEAR, LATER, ZERO = ("Scope 1 and 2 emissions fall by 42 % by 2030", "Scope 3 emissions fall by 25 % by 2035", "We commit to net zero by 2050")


def _goal(name: str, year: int, quote: str, kind: str):
    return _object(_fact(year, quote, "cg_target_year", None, year=None), _fact(kind, quote, "cg_kind", None, year=None), name=name)


async def test_every_printed_target_is_a_row_of_its_own(pg, fake_llm, monkeypatch):  # AC-15
    async def no_group(*args, **kw):
        return {}

    async def nothing(*args, **kw):
        return [], False, []

    monkeypatch.setattr(checked_group, "read_group", no_group)
    monkeypatch.setattr(pipeline, "extract_one_field", nothing)
    goals = [_goal("Scope 1 and 2 by 2030", 2030, NEAR, "absolute"), _goal("Scope 3 by 2035", 2035, LATER, "absolute"), _goal("Net zero by 2050", 2050, ZERO, "net_zero")]
    types = [t for t in SCHEMA.object_types if t.type_id == "climate_goal"]
    fields = [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in SCHEMA.fields if f.object_type in (None, "climate_goal")]
    report = _document([_page("Contents"), _page("Climate targets", NEAR, LATER, ZERO)])
    rows = await _run(fake_llm(_script(goals)), SCHEMA.model_copy(update={"fields": fields, "object_types": types}), report)
    assert [(r.object_name, r.value) for r in rows if r.field_id == "cg_target_year"] == [
        ("Scope 1 and 2 by 2030", 2030), ("Scope 3 by 2035", 2035), ("Net zero by 2050", 2050)]
    assert not any("conflict" in r.review_reasons for r in rows)
