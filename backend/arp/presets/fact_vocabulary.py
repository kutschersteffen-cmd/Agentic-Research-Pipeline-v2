"""The fact vocabularies (spec page-reading-fact-vocabulary, slice 5): cement companies, executive pay and green bonds. Each is a
data file under `data/`: object types, each with the features a report states about one object of it."""

from __future__ import annotations

import json
from pathlib import Path

from arp.core.rule_formula import FormulaError, parse
from arp.schemas.datapoints import ApplicabilityRules, CheckConfig, DataPointSchema, FieldDefinition
from arp.schemas.object_types import ObjectType
from arp.schemas.rules import FormulaRule

CEMENT_SCHEMA_ID = "sch_facts_cement"
PAY_SCHEMA_ID = "sch_facts_pay"
GREEN_BONDS_SCHEMA_ID = "sch_facts_green_bonds"
ESG_GENERAL_SCHEMA_ID = "sch_facts_esg_general"
ESG_SECTOR_SCHEMA_ID = "sch_facts_esg_sector"

_DATA = Path(__file__).parent / "data"


def build_cement_facts_schema() -> DataPointSchema:
    return _schema("facts_cement.json")


def build_pay_facts_schema() -> DataPointSchema:
    return _schema("facts_pay.json")


def build_green_bond_facts_schema() -> DataPointSchema:
    return _schema("facts_green_bonds.json")


def build_esg_general_facts_schema() -> DataPointSchema:
    return _schema("facts_esg_general.json")


def build_esg_sector_facts_schema() -> DataPointSchema:
    return _schema("facts_esg_sector.json")


def _schema(file_name: str) -> DataPointSchema:
    data = json.loads((_DATA / file_name).read_text(encoding="utf-8"))
    types = data["object_types"]
    return DataPointSchema(
        schema_id=data["schema_id"], name=data["name"], description=data["description"],
        fields=[field for t in types for field in _type_fields(t, data["sector_codes"])],
        object_types=[ObjectType(**{k: v for k, v in t.items() if k not in ("features", "sector_codes")}, doc_types=data["doc_types"]) for t in types],
    )


def _type_fields(object_type: dict, sector_codes: list[str]) -> list[FieldDefinition]:
    """The fields of one object type; a rule of a feature is written as text over the names of the type's own fields."""
    fields = [_field(f, object_type["type_id"], object_type.get("sector_codes", sector_codes)) for f in object_type["features"]]
    own = [f.for_formulas() for f in fields]
    return [f.model_copy(update={"rules": [_rule(r, own) for r in feature.get("rules", [])]}) for f, feature in zip(fields, object_type["features"], strict=True)]


def _rule(rule: dict, own: list) -> FormulaRule:
    try:
        test = parse(rule["formula"], own)
        only_if = parse(rule["only_if"], own, beside=test) if "only_if" in rule else None
    except FormulaError as error:
        raise ValueError(f"rule {rule['rule_id']}: {error.message}") from error
    return FormulaRule(rule_id=rule["rule_id"], kind="formula", test=test, only_if=only_if, if_broken=rule.get("if_broken", "review"), examples=rule["examples"])


def _field(feature: dict, type_id: str, sector_codes: list[str]) -> FieldDefinition:
    low, high = feature.get("range", (None, None))
    amount = feature["type"] in ("number", "currency_amount")
    return FieldDefinition(
        field_id=feature["id"], name=feature["name"], description=feature["definition"], data_type=feature["type"],
        unit=feature.get("unit"), allowed_values=feature.get("values"), seed_keywords=feature["keywords"],
        extraction_instructions=f"Do not use: {feature['not_to_use']}" if "not_to_use" in feature else "",
        required=False, high_risk=False, version=feature.get("version", 1), check_config=CheckConfig(min_value=low, max_value=high, non_negative=amount and low is None),
        applicability_rules=ApplicabilityRules(sector_codes=sector_codes) if sector_codes else None,
        object_type=type_id, distinguish=feature.get("distinguish", {}),
    )
