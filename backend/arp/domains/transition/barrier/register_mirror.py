"""The rule book's measured facts as one read-only schema in the register (spec schema-workbench, decisions 5 and 6).

`rule_book.json` stays the source: this builds the mirror the register shows and releases, nothing reads it back."""

from __future__ import annotations

import re

from arp.domains.transition.barrier.extraction import field_for
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.transition_data.data_files import check_rule_book, data_dir
from arp.transition_data.rule_book import FactDef, RuleBook, load_rule_book

RULEBOOK_SCHEMA_ID = "sch_transition_rulebook"
_LIFECYCLE = {"status", "version", "effective_from"}
_YEAR_SENTENCE = re.compile(r"\s?The current year is \d+\.\s?")


def _content(field: FieldDefinition) -> dict:
    return field.model_dump(mode="json", exclude=_LIFECYCLE)


# What a percentage fact is a share of, by criterion code and fact id; a rate in `unit/per` is measured against one `per`.
_SHARE_OF = {
    "PWR-T2.curtailment": "the wind and solar generation of the region", "STL-R2.coverage": "the steel demand of the region",
    "STL-D1.offtake_share": "the announced low-carbon steel capacity", "CEM-D1.coverage": "the low-carbon cement capacity",
    "MIN-T1.order_share": "the orders of mining equipment", "MIN-R2.min_share": "the value of the critical minerals",
    "SHP-T1.alt_share": "the new ship orders", "HDT-R1.zev_share": "the sales of new heavy trucks in 2030",
    "OGU-T1.coverage": "the oil and gas production of the region", "OGU-D1.demand_change": "the oil and gas demand today",
    "HDT-D1.density": "100 km of the primary freight corridors"}
_SHARE_LIMITS = CheckConfig(min_value=0.0, max_value=100.0)


def _number_keys(code: str, fact: FactDef) -> dict:
    """The template keys of a measured number: a value of the latest year, limits, what it is measured against."""
    kind = "change" if fact.id == "demand_change" else "actual"
    per = fact.unit.partition("/")[2] if fact.unit and "/" in fact.unit else None
    measured = _SHARE_OF.get(f"{code}.{fact.id}") or (f"one {'year' if per == 'yr' else per}" if per else None)
    limits = _SHARE_LIMITS if fact.unit == "%" and kind == "actual" else CheckConfig(min_value=-100.0, max_value=100.0) if kind == "change" else (
        CheckConfig(min_value=1.0, max_value=9.0) if fact.unit == "TRL" else CheckConfig(non_negative=True))
    return {"value_kind": kind, "measured_against": measured, "check_config": limits,
            "does_not_count": "A forecast, a target, a figure of another year than the latest reported, or a figure of another region."}


def _mirror_field(code: str, fact: FactDef, conversions: list[dict]) -> FieldDefinition:
    built = field_for(fact, code, conversions)
    keys: dict = {"whose": "part", "part": "the region the criterion rates", "part_words": ["region", "country", "market"], "group": code}
    if built.data_type == FieldDataType.NUMBER:
        keys.update(_number_keys(code, fact))
    elif built.data_type == FieldDataType.BOOLEAN:
        keys["does_not_count"] = "A plan, a proposal, a pilot or a statement of intent that is not yet in force or operating."
    return built.model_copy(update={
        "field_id": f"tb_{code.lower().replace('-', '_')}_{fact.id}",
        "name": fact.label,
        "unit": fact.unit,
        "extraction_instructions": _YEAR_SENTENCE.sub(" ", built.extraction_instructions).strip(),
        **keys,
    })


def build_rulebook_schema(rule_book: RuleBook, released: DataPointSchema | None) -> DataPointSchema:
    """One field per measured fact occurrence, in criterion then fact order. A field keeps the version of the
    released mirror while its content is unchanged; changed content gets max(rule book version, last version + 1)."""
    last = {f.field_id: f for f in released.fields} if released else {}
    fields = []
    for code, criterion in rule_book.criteria.items():
        for fact in criterion.facts:
            if fact.type is None:  # computed facts have no value to extract
                continue
            field = _mirror_field(code, fact, rule_book.conversions)
            prev = last.get(field.field_id)
            if prev is None:
                field = field.model_copy(update={"version": rule_book.version})
            elif _content(prev) == _content(field):
                field = prev
            else:
                field = field.model_copy(update={"version": max(rule_book.version, prev.version + 1)})
            fields.append(field)
    return DataPointSchema(
        schema_id=RULEBOOK_SCHEMA_ID, name="Transition rule book",
        description=f"Read-only mirror of rule_book.json v{rule_book.version}", fields=fields,
    )


def mirror_from_data_dir(released: DataPointSchema | None) -> DataPointSchema:
    """The mirror of the rule book in the configured data directory; a missing or invalid book raises `RuleBookError`."""
    directory = data_dir()
    check_rule_book(directory)
    return build_rulebook_schema(load_rule_book(directory)[0], released)
