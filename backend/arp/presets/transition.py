"""Transition (spec nine-fact-schemas): what a report prints on the climate transition, in one schema.

It holds the core of 12, fields of the older transition schemas as they stand there, and its own fields and lists from
`data/facts_transition.json`. Choosing one of several targets or judging a plan is a later step, never a question here."""

from __future__ import annotations

from arp.presets.fact_vocabulary import schema_beside
from arp.presets.green_core import core_fields
from arp.presets.transition_numbers import build_transition_numbers_schema
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.transition_data.presets.capex import build_transition_capex_schema
from arp.transition_data.presets.delivery_kpis import build_transition_delivery_kpis_schema
from arp.transition_data.presets.plan_actions import build_transition_plan_actions_schema

SCHEMA_ID = "sch_transition"

_AFTER_THE_CORE = [  # the order of the spec
    "tp_h_scope1_emissions", "tr_scope2_market", "tr_scope2_location", "tp_h_scope3_emissions", "tn_assurance", "tr_framework",
    "tc_capex_total_planned", "tr_green_capex_planned", "tr_green_capex_share_planned", "tc_rnd_total", "tr_green_rnd", "tr_green_rnd_share",
    "tr_new_coal_plant", "tr_new_blast_furnace", "tr_new_oil_gas", "tr_new_oil_gas_year",
    "ta_operates_eu", "ta_operates_us", "ta_operates_cn", "ta_assumed_carbon_price", "ta_assumed_h2_cost",
    "tc_alt_fuel_share_pct", "tc_nh3_electrolytic_pct", "tc_meoh_electrolytic_pct", "tc_electrolysis_lc_power_pct", "tc_ccs_capex_share_pct",
    "tc_zev_sales_share_pct", "tc_fleet_lc_share_pct", "tc_saf_share_pct", "tc_ship_lc_fuel_share_pct",
    "tr_board_body", "tr_board_updates", "tr_board_reviews_targets", "tr_board_approved_plan", "tr_board_climate_member", "tr_management_role",
    "tr_offsets", "tr_lobbying_report",
]
_ASKED_LIKE_TOTAL_RND = ("tr_green_rnd", "tr_green_rnd_share")


def build_transition_schema() -> DataPointSchema:
    own = schema_beside("facts_transition.json", [])
    single = _older_fields() | {f.field_id: f for f in own.fields if not f.object_type}
    for field_id in _ASKED_LIKE_TOTAL_RND:
        single[field_id] = single[field_id].model_copy(update={"applicability_rules": single["tc_rnd_total"].applicability_rules})
    lists = [f for f in own.fields if f.object_type]
    return DataPointSchema(**{**dict(own), "fields": [*core_fields(), *(single[i] for i in _AFTER_THE_CORE), *lists]})


def _older_fields() -> dict[str, FieldDefinition]:
    """The fields of the older transition schemas by id, unchanged."""
    older = (build_transition_numbers_schema, build_transition_capex_schema, build_transition_plan_actions_schema, build_transition_delivery_kpis_schema)
    return {f.field_id: f for build in older for f in build().fields}
