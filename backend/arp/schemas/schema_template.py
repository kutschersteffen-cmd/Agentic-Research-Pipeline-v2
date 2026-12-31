"""The one template every extraction schema is filled by: its entries, and what a field still misses."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

NUMERIC = frozenset({FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE})
MIN_WORDS = 3


class TemplateEntry(BaseModel):
    """One line of the template: an entry of a field, when it is needed, how it is filled, an example."""

    name: str
    keys: list[str] = Field(description="The keys of `FieldDefinition` that hold it.")
    needed: str
    how: str
    example: str
    level: int | None = Field(default=None, ge=1, le=3, description="The level of a check rule; empty for the other entries.")


def _entry(name: str, keys: str, needed: str, how: str, example: str, level: int | None = None) -> TemplateEntry:
    return TemplateEntry(name=name, keys=keys.split(), needed=needed, how=how, example=example, level=level)


TEMPLATE: tuple[TemplateEntry, ...] = (
    _entry("Field name", "name", "Always", "What a person would call it. No codes.", "Low-carbon capex share"),
    _entry("What it asks", "description", "Always", "One sentence that leads two people to the same answer.",
           "Low-carbon capex as a percentage of total capex."),
    _entry("Unit", "data_type unit unit_as_printed", "For numbers",
           "The unit every value is converted to. An amount keeps the currency of the report. “As printed” only when companies use different units.",
           "%"),
    _entry("Group", "group", "From 10 fields on", "Fields that stand together in a report. They can be read in one go.", "Capex"),
    _entry("Whose value", "whose", "Always, except in a list of items",
           "The whole company, a part of it, or either. In a list the item says it.", "The whole company"),
    _entry("Which part", "part", "For a part", "The business, country or site, in words.", "The cement business"),
    _entry("Words for the part", "part_words", "For a part", "The words that name the part in a report.", "cement, clinker"),
    _entry("Which value", "value_kind", "For numbers", "Actual, base year, target or change. Everything planned is a target. “Either” when a plan and a fact both count and the entry says which it is.", "Actual"),
    _entry("Measured against", "measured_against", "For percentages, changes and rates",
           "The total, the earlier year or the one unit it relates to.", "Total capex"),
    _entry("What counts", "extraction_instructions", "Always", "What belongs to the value, and where a report states it.",
           "Spending the company reports as Taxonomy-aligned."),
    _entry("What does not count", "does_not_count", "For numbers and yes or no", "At least the value it is most easily confused with.",
           "Spending that is only Taxonomy-eligible"),
    _entry("Words for the value", "seed_keywords", "Always", "Three or more, as reports print them.", "low-carbon capex, green capex, CapEx KPI"),
    _entry("Limits of the value", "check_config", "For numbers", "Lowest and highest value, or never negative. A broken limit is read again, then a person decides.",
           "0 to 100 %", 1),
    _entry("Rules between fields", "check_config rules", "When fields depend on each other",
           "A sum, a part and its whole, a ratio, or a formula with one example that keeps it and one that breaks it. Broken: read again, then a person decides.",
           "Low-carbon capex is not larger than total capex", 2),
    _entry("Plausibility", "check_config rules", "For numbers",
           "How far a value may move from one year to the next, half of it unless you set it, or a formula that only warns.",
           "100 last year, 170 this year: warning", 3),
)


def needs_measure(field: FieldDefinition) -> bool:
    """A percentage, a change and a rate mean nothing without what they are measured against."""
    return field.data_type in NUMERIC and (
        field.data_type == FieldDataType.PERCENTAGE or field.value_kind == "change" or re.search(r"/|\bper\b", field.unit or "") is not None)


def _blank(text: str | None) -> bool:
    return not (text or "").strip()


def open_entries(field: FieldDefinition) -> list[str]:
    """The names of the entries the template still misses in a field, in its order; none for a field made from others."""
    if field.derived_rule or field.computed_from:
        return []
    number = field.data_type in NUMERIC
    part = field.whose == "part"
    limits = field.check_config
    missing = {
        "Field name": _blank(field.name),
        "What it asks": _blank(field.description),
        "Unit": field.data_type == FieldDataType.NUMBER and _blank(field.unit) and not field.unit_as_printed,
        "Whose value": field.object_type is None and field.whose is None,
        "Which part": part and _blank(field.part),
        "Words for the part": part and not field.part_words,
        "Which value": number and field.value_kind is None,
        "Measured against": needs_measure(field) and _blank(field.measured_against),
        "What counts": _blank(field.extraction_instructions),
        "What does not count": (number or field.data_type == FieldDataType.BOOLEAN) and _blank(field.does_not_count),
        "Words for the value": len(field.seed_keywords) < MIN_WORDS,
        "Limits of the value": number and limits.min_value is None and limits.max_value is None and not limits.non_negative,
    }
    return [name for name, open_ in missing.items() if open_]


def template_problem(schema: DataPointSchema) -> str | None:
    """Why the template keeps this schema from being released, naming the first field with a gap."""
    gaps = [(f.name or f.field_id, names) for f in schema.fields if (names := open_entries(f))]
    if not gaps:
        return None
    (name, names), more = gaps[0], len(gaps) - 1
    others = f" {more} more {'field has' if more == 1 else 'fields have'} gaps." if more else ""
    return f"“{name}” is not filled yet: {', '.join(names)}.{others}"
