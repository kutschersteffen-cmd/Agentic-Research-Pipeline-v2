"""The fact vocabularies (spec page-reading-fact-vocabulary, slice 5): cement companies, executive pay and green bonds. Each is a
data file under `data/`: object types, each with the features a report states about one object of it."""

from __future__ import annotations

import json
from pathlib import Path

from arp.schemas.datapoints import ApplicabilityRules, CheckConfig, DataPointSchema, FieldDefinition
from arp.schemas.object_types import ObjectType

CEMENT_SCHEMA_ID = "sch_facts_cement"
PAY_SCHEMA_ID = "sch_facts_pay"
GREEN_BONDS_SCHEMA_ID = "sch_facts_green_bonds"

_DATA = Path(__file__).parent / "data"


def build_cement_facts_schema() -> DataPointSchema:
    return _schema("facts_cement.json")


def build_pay_facts_schema() -> DataPointSchema:
    return _schema("facts_pay.json")


def build_green_bond_facts_schema() -> DataPointSchema:
    return _schema("facts_green_bonds.json")


def _schema(file_name: str) -> DataPointSchema:
    data = json.loads((_DATA / file_name).read_text(encoding="utf-8"))
    types = data["object_types"]
    return DataPointSchema(
        schema_id=data["schema_id"], name=data["name"], description=data["description"],
        fields=[_field(feature, t["type_id"], data["sector_codes"]) for t in types for feature in t["features"]],
        object_types=[ObjectType(**{k: v for k, v in t.items() if k != "features"}, doc_types=data["doc_types"]) for t in types],
    )


def _field(feature: dict, type_id: str, sector_codes: list[str]) -> FieldDefinition:
    low, high = feature.get("range", (None, None))
    amount = feature["type"] in ("number", "currency_amount")
    return FieldDefinition(
        field_id=feature["id"], name=feature["name"], description=feature["definition"], data_type=feature["type"],
        unit=feature.get("unit"), allowed_values=feature.get("values"), seed_keywords=feature["keywords"],
        extraction_instructions=f"Do not use: {feature['not_to_use']}" if "not_to_use" in feature else "",
        required=False, high_risk=False, version=1, check_config=CheckConfig(min_value=low, max_value=high, non_negative=amount and low is None),
        applicability_rules=ApplicabilityRules(sector_codes=sector_codes) if sector_codes else None,
        object_type=type_id, distinguish=feature.get("distinguish", {}),
    )
