"""Sector figures that decide how far a company is on its transition: 150 fields in 16 sectors, one value per fiscal year.

The field list is the data file `data/sector_kpis.json`. Each field applies only to its sector's ISIC codes; the schema as
a whole applies only to companies with a code (`default_applicability`)."""

from __future__ import annotations

import json
from pathlib import Path

from arp.schemas.datapoints import (
    ApplicabilityRules,
    CheckConfig,
    DataPointSchema,
    FieldDataType,
    FieldDefinition,
)
from arp.schemas.rules import ComputedFrom, ComputedRule
from arp.transition_data.presets.delivery_kpis import SCHEMA_ID as DELIVERY_SCHEMA_ID
from arp.transition_data.presets.delivery_kpis import build_transition_delivery_kpis_schema
from arp.transition_data.presets.plan import SCHEMA_ID as PLAN_SCHEMA_ID
from arp.transition_data.presets.plan import build_transition_plan_schema

SCHEMA_ID = "sch_sector_kpis"

_DATA = json.loads((Path(__file__).parent / "data" / "sector_kpis.json").read_text(encoding="utf-8"))
SECTORS: list[dict] = _DATA["sectors"]
FIELD_SECTOR: dict[str, str | None] = {f["id"]: f["sector"] for f in _DATA["fields"]}

_COMMON = (
    "Report each financial year stated, under that year's period_end. Unless the definition asks for a stated plan, "
    "target or order, report only figures the company states as achieved, never a target, plan or forecast. Give the "
    "unit as the report prints it; it is converted afterwards. Use the group level as consolidated in the report: a "
    "figure for a part of the group is not a value for the group."
)
_REUSED = {PLAN_SCHEMA_ID: build_transition_plan_schema, DELIVERY_SCHEMA_ID: build_transition_delivery_kpis_schema}


def _field(entry: dict, codes: list[str]) -> FieldDefinition:
    check = dict(entry["checks"])
    rules = [ComputedRule(**r) for r in check.pop("rules", [])]
    computed = check.pop("computed_from", None)
    never = f" Do not use: {entry['not_to_use']}" if entry.get("not_to_use") else ""
    return FieldDefinition(
        field_id=entry["id"], name=entry["name"], description=entry["definition"], data_type=FieldDataType(entry["type"]),
        unit=entry["unit"], extraction_instructions=(f"{entry['definition']}{never} {_COMMON}"
                                                      if computed is None else "Computed from other fields; never extracted."),
        seed_keywords=entry["keywords"], required=False, high_risk=True, version=1,
        check_config=CheckConfig(**check), rules=rules, computed_from=ComputedFrom(**computed) if computed else None,
        applicability_rules=ApplicabilityRules(sector_codes=codes),
    )


def sector_of(field: FieldDefinition) -> str | None:
    """The sector a field belongs to (by its own id or the id it was copied from); none outside this preset."""
    return FIELD_SECTOR.get(field.field_id) or FIELD_SECTOR.get(field.source_field_id or "")


def _all_codes() -> list[str]:
    return [code for sector in SECTORS for code in sector["codes"]]


def build_sector_kpis_schema() -> DataPointSchema:
    codes = {s["id"]: s["codes"] for s in SECTORS}
    reused = {}
    for entry in _DATA["fields"]:
        if "reuse" in entry:
            reused[entry["id"]] = next(f for f in _REUSED[entry["reuse"]]().fields if f.field_id == entry["id"])
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Sector KPIs",
        description="Physical and financial figures per sector, such as capacity, production, fuel mix and sector intensities; one value per fiscal year.",
        fields=[reused[e["id"]] if "reuse" in e else _field(e, codes[e["sector"]]) for e in _DATA["fields"]],
        default_applicability=ApplicabilityRules(sector_codes=_all_codes(), unknown_sector="exclude"),
    )
