"""Preset DataPointSchemas, installed into the SchemaRegistry on demand."""

from __future__ import annotations

from collections.abc import Callable

from arp.db.fields import SchemaRegistry
from arp.presets.company_profile import build_company_profile_schema
from arp.presets.eu_taxonomy import SCHEMA_ID as EU_TAXONOMY_SCHEMA_ID
from arp.presets.eu_taxonomy import build_eu_taxonomy_schema
from arp.presets.fact_vocabulary import (
    AI_SCHEMA_ID,
    CEMENT_SCHEMA_ID,
    ESG_GENERAL_SCHEMA_ID,
    ESG_SECTOR_SCHEMA_ID,
    GREEN_BONDS_SCHEMA_ID,
    PAY_SCHEMA_ID,
    PROXY_SCHEMA_ID,
    build_ai_schema,
    build_cement_facts_schema,
    build_esg_general_facts_schema,
    build_esg_sector_facts_schema,
    build_green_bond_facts_schema,
    build_pay_facts_schema,
    build_proxy_schema,
)
from arp.presets.green import SCHEMA_ID as GREEN_SCHEMA_ID
from arp.presets.green import build_green_schema
from arp.presets.green_bond_report import SCHEMA_ID as GREEN_BOND_REPORT_SCHEMA_ID
from arp.presets.green_bond_report import build_green_bond_report_schema
from arp.presets.nature_numbers import SCHEMA_ID as NATURE_NUMBERS_SCHEMA_ID
from arp.presets.nature_numbers import build_nature_numbers_schema
from arp.presets.sector_kpis import SCHEMA_ID as SECTOR_KPIS_SCHEMA_ID
from arp.presets.sector_kpis import build_sector_kpis_schema
from arp.presets.segment_revenue import build_segment_revenue_schema
from arp.presets.transition import SCHEMA_ID as TRANSITION_SCHEMA_ID
from arp.presets.transition import build_transition_schema
from arp.presets.transition_numbers import SCHEMA_ID as TRANSITION_NUMBERS_SCHEMA_ID
from arp.presets.transition_numbers import build_transition_numbers_schema
from arp.schemas.company_profile_fields import SCHEMA_ID as COMPANY_PROFILE_SCHEMA_ID
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.segment_fields import SCHEMA_ID as SEGMENT_REVENUE_SCHEMA_ID
from arp.schemas.template_fill import filled
from arp.transition_data.presets.capex import SCHEMA_ID as TRANSITION_CAPEX_SCHEMA_ID
from arp.transition_data.presets.capex import build_transition_capex_schema
from arp.transition_data.presets.delivery_kpis import SCHEMA_ID as TRANSITION_DELIVERY_KPIS_SCHEMA_ID
from arp.transition_data.presets.delivery_kpis import build_transition_delivery_kpis_schema
from arp.transition_data.presets.plan import SCHEMA_ID as TRANSITION_PLAN_SCHEMA_ID
from arp.transition_data.presets.plan import build_transition_plan_schema
from arp.transition_data.presets.plan_actions import SCHEMA_ID as TRANSITION_PLAN_ACTIONS_SCHEMA_ID
from arp.transition_data.presets.plan_actions import build_transition_plan_actions_schema

BUILDERS: dict[str, Callable[[], DataPointSchema]] = {
    GREEN_SCHEMA_ID: build_green_schema,
    EU_TAXONOMY_SCHEMA_ID: build_eu_taxonomy_schema,
    TRANSITION_PLAN_SCHEMA_ID: build_transition_plan_schema,
    TRANSITION_CAPEX_SCHEMA_ID: build_transition_capex_schema,
    TRANSITION_PLAN_ACTIONS_SCHEMA_ID: build_transition_plan_actions_schema,
    TRANSITION_DELIVERY_KPIS_SCHEMA_ID: build_transition_delivery_kpis_schema,
    SECTOR_KPIS_SCHEMA_ID: build_sector_kpis_schema,
    SEGMENT_REVENUE_SCHEMA_ID: build_segment_revenue_schema,
    TRANSITION_NUMBERS_SCHEMA_ID: build_transition_numbers_schema,
    NATURE_NUMBERS_SCHEMA_ID: build_nature_numbers_schema,
    COMPANY_PROFILE_SCHEMA_ID: build_company_profile_schema,
    GREEN_BOND_REPORT_SCHEMA_ID: build_green_bond_report_schema,
    CEMENT_SCHEMA_ID: build_cement_facts_schema,
    PAY_SCHEMA_ID: build_pay_facts_schema,
    GREEN_BONDS_SCHEMA_ID: build_green_bond_facts_schema,
    ESG_GENERAL_SCHEMA_ID: build_esg_general_facts_schema,
    ESG_SECTOR_SCHEMA_ID: build_esg_sector_facts_schema,
    AI_SCHEMA_ID: build_ai_schema,
    PROXY_SCHEMA_ID: build_proxy_schema,
    TRANSITION_SCHEMA_ID: build_transition_schema,
}

# What Argus Setup offers as Standard, in this order (spec nine-fact-schemas).
SETUP_SCHEMAS: tuple[str, ...] = (
    "sch_ai", GREEN_SCHEMA_ID, EU_TAXONOMY_SCHEMA_ID, NATURE_NUMBERS_SCHEMA_ID, PAY_SCHEMA_ID, GREEN_BONDS_SCHEMA_ID,
    "sch_proxy", COMPANY_PROFILE_SCHEMA_ID, "sch_transition",
)

# every preset leaves the register filled to the central template (spec schema-per-extraction)
PRESETS: dict[str, Callable[[], DataPointSchema]] = {pid: (lambda build=build: filled(build())) for pid, build in BUILDERS.items()}


def install_preset(preset_id: str, registry: SchemaRegistry) -> DataPointSchema:
    """Saves the preset; the registry only versions on a content change, so repeats are no-ops."""
    return registry.save(PRESETS[preset_id]())
