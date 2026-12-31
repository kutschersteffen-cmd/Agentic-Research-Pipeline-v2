"""The template keys of the shipped presets (spec schema-per-extraction, slice 2).

`data/template_fill.json` holds, per field id, the keys the central template asks for; `scripts/template_fill.py` writes it. A field that several
presets share gets the same keys in each, so its content and version are the same everywhere. Drafted by ARP, not yet checked by a person."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from arp.schemas.datapoints import DataPointSchema, FieldDefinition

NOTE = "Template keys drafted by ARP, not yet checked by a person."
_FILE = Path(__file__).with_name("data") / "template_fill.json"
disabled = False  # `scripts/template_fill.py` turns it on to read the schemas as their modules build them


@cache
def _fills() -> dict[str, dict]:
    return json.loads(_FILE.read_text())


def _field(f: FieldDefinition) -> FieldDefinition:
    keys = _fills().get(f.field_id)
    if not keys:
        return f
    keys = dict(keys)
    check = keys.pop("check_config", None)
    update = {**keys, "version": f.version + keys.pop("rev", 1)}  # `rev`: how often the generator changed these keys
    if check:
        update["check_config"] = f.check_config.model_copy(update=check)
    return f.model_copy(update=update)


def filled(schema: DataPointSchema) -> DataPointSchema:
    """The schema with the template keys of every field, and the sentence that says who drafted them."""
    if disabled:
        return schema
    description = schema.description if schema.description.endswith(NOTE) else f"{schema.description} {NOTE}".strip()
    return schema.model_copy(update={"fields": [_field(f) for f in schema.fields], "description": description})
