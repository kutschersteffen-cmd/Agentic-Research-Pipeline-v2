"""A test schema with every entry the schema template asks for, so that the release endpoint takes it."""

from __future__ import annotations

from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDefinition
from arp.schemas.schema_template import MIN_WORDS, NUMERIC, needs_measure


def filled(schema: DataPointSchema) -> DataPointSchema:
    """Only the gaps are filled: what the schema says already stays."""
    return schema.model_copy(update={"fields": [_filled(f) for f in schema.fields]})


def _filled(field: FieldDefinition) -> FieldDefinition:
    number = field.data_type in NUMERIC
    limits = field.check_config
    without_limits = limits.min_value is None and limits.max_value is None and not limits.non_negative
    done = field.model_copy(update={
        "description": field.description or "What it asks.", "extraction_instructions": field.extraction_instructions or "What counts.",
        "unit": field.unit or ("t" if field.data_type == "number" else None), "whose": field.whose or "company",
        "value_kind": field.value_kind or ("actual" if number else None), "does_not_count": field.does_not_count or "Estimates",
        "seed_keywords": (field.seed_keywords + ["one", "two", "three"])[:max(MIN_WORDS, len(field.seed_keywords))],
        "check_config": CheckConfig(**{**limits.model_dump(), "non_negative": True}) if number and without_limits else limits,
    })
    return done.model_copy(update={"measured_against": done.measured_against or "The total"}) if needs_measure(done) else done
