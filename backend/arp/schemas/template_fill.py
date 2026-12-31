"""The template keys of the shipped presets (spec schema-per-extraction, slice 2).

`data/template_fill.json` holds, per field id, the keys the central template asks for; `scripts/template_fill.py` writes it. A field that several
presets share gets the same keys in each, so its content and version are the same everywhere. Drafted by ARP, not yet checked by a person."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

NOTE = "Template keys drafted by ARP, not yet checked by a person."
_FILE = Path(__file__).with_name("data") / "template_fill.json"
MILLIONS = {"m": "million"}  # reports print "€m", "USDm" and "SEK m" for millions; a capital M ("$M") stays unclear and goes to a person
PER_YEAR = "per year"  # the key arp.normalise.value reads: a yearly unit means the unit itself
YEARLY = {"gbf_avoided_co2", "gbf_generation", "gbf_energy_savings"}  # impact figures of green bond reports, stated for one year
disabled = False  # `scripts/template_fill.py` turns it on to read the schemas as their modules build them


@cache
def _fills() -> dict[str, dict]:
    return json.loads(_FILE.read_text())


def _field(f: FieldDefinition) -> FieldDefinition:
    keys = _fills().get(f.field_id)
    if keys:
        keys = dict(keys)
        check = keys.pop("check_config", None)
        update = {**keys, "version": f.version + 1}
        if check:
            update["check_config"] = f.check_config.model_copy(update=check)
        f = f.model_copy(update=update)
    return _with_units(f)


def _with_units(f: FieldDefinition) -> FieldDefinition:
    """An amount read from a report knows what "m" means there, a yearly figure that "MWh/year" is its MWh. One version more, as a released
    field never changes under its number."""
    if f.computed_from or f.derived_rule:
        return f
    meant = MILLIONS if f.data_type is FieldDataType.CURRENCY_AMOUNT else {PER_YEAR: ""} if f.field_id in YEARLY else None
    if meant is None:
        return f
    check = f.check_config.model_copy(update={"unit_texts": {**meant, **f.check_config.unit_texts}})
    return f.model_copy(update={"version": f.version + 1, "check_config": check})


def filled(schema: DataPointSchema) -> DataPointSchema:
    """The schema with the template keys of every field, and the sentence that says who drafted them."""
    if disabled:
        return schema
    description = schema.description if schema.description.endswith(NOTE) else f"{schema.description} {NOTE}".strip()
    return schema.model_copy(update={"fields": [_field(f) for f in schema.fields], "description": description})
