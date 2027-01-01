"""Every schema as one card of the schema crate in the Workbench (spec schema-crate): its group, its size and how many of its fields each
level of the check rules covers."""

from __future__ import annotations

import re
from collections.abc import Callable

from arp.checks.field_rules import rule_level
from arp.db.fields import SchemaRegistry
from arp.presets.registry import PRESETS
from arp.runtime.extraction_kinds import EXTRACTION_KINDS, ExtractionKind
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.schema_template import NUMERIC, open_entries

GROUPS = ("standard", "domain", "research", "rulebook", "own")
_KIND_GROUPS = {
    **dict.fromkeys(("transition_research", "news_topic_tags", "news_controversy", "news_relevance"), "research"),
    **dict.fromkeys(("transition_rulebook", "theme_activity_values"), "rulebook"),
}


def _kind_group(entry: ExtractionKind) -> str:
    return "standard" if entry.schema_id in PRESETS else _KIND_GROUPS.get(entry.kind, "domain")


def _levels(field: FieldDefinition) -> set[int]:
    """The levels of the check rules that say something about this field; the checks every value gets, such as its type, do not count."""
    limits = field.check_config
    levels = {rule_level(key, field) for key in field.rule_keys()}
    if limits.min_value is not None or limits.max_value is not None or limits.non_negative or field.allowed_values:
        levels.add(1)
    if field.data_type in NUMERIC and limits.prior_change_max is not None:
        levels.add(3)
    return levels


def _counts(schema: DataPointSchema | None) -> dict:
    if schema is None:
        return dict.fromkeys(("version", "released", "fields", "numbers", "groups", "level_1", "level_2", "level_3", "with_gaps"))
    levels = [_levels(f) for f in schema.fields]
    return {
        "version": schema.version, "released": schema.release_flag, "fields": len(schema.fields),
        "numbers": sum(f.data_type in NUMERIC for f in schema.fields), "groups": len({f.group for f in schema.fields if f.group}),
        **{f"level_{n}": sum(n in found for found in levels) for n in (1, 2, 3)},
        "with_gaps": sum(bool(open_entries(f)) for f in schema.fields),
    }


def _in_words(kind: str) -> str:
    return re.sub(r"_v\d+$", "", kind).replace("_", " ").capitalize()


def schema_cards(registry: SchemaRegistry, of_theme: Callable[[str], bool]) -> list[dict]:
    """One card per kind of extraction and per schema of the register no kind reads, each with the latest version. `of_theme` says whether
    Theme Lab made a schema id."""
    latest = {schema.schema_id: schema for schema in registry.latest_all()}
    cards = []
    for entry in EXTRACTION_KINDS:
        schema = latest.pop(entry.schema_id, None)
        cards.append({"id": entry.schema_id or entry.kind, "kind": entry.kind, "schema_id": entry.schema_id,
                      "name": schema.name if schema else _in_words(entry.kind), "group": _kind_group(entry), **_counts(schema)})
    for schema in sorted(latest.values(), key=lambda s: (s.name.casefold(), s.schema_id)):
        cards.append({"id": schema.schema_id, "kind": None, "schema_id": schema.schema_id, "name": schema.name,
                      "group": "rulebook" if of_theme(schema.schema_id) else "own", **_counts(schema)})
    return sorted(cards, key=lambda card: GROUPS.index(card["group"]))
