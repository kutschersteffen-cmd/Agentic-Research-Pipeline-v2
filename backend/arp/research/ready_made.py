"""The values of Theme Lab for one activity as a schema of its own (spec schema-template, "Ready-made values")."""

from __future__ import annotations

from arp.core.errors import ClientInputError
from arp.research.taxonomy_schema import GROUPS, ONLY_WITH_GRAPH, SCHEMA_ORDER, VALUES, Value, generated_field
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.thematic import ActivityDefinition


class IncompleteStart(ClientInputError):
    """The activity, its words or the chosen values are missing or wrong."""

    status_code = 422


OFFERED: tuple[Value, ...] = tuple(v for v in VALUES if v.key not in ONLY_WITH_GRAPH)


def offered_groups() -> list[tuple[str, str, list[Value]]]:
    """Key, name and values of each group that a schema can start with."""
    return [(key, name, [v for v in OFFERED if v.group == key]) for key, name, _question in GROUPS]


def _problem(activity: str, words: list[str], keys: list[str]) -> str | None:
    if not activity:
        return "Name the activity."
    if not words:
        return "Give at least one word for the activity."
    if not keys:
        return "Choose at least one value."
    unknown = [k for k in keys if k not in {v.key for v in OFFERED}]
    return f"Unknown value: {unknown[0]}." if unknown else None


def activity_schema(schema_id: str, name: str, field_prefix: str, activity: str, words: list[str], keys: list[str]) -> DataPointSchema:
    """One field per key, made by the same code as Theme Lab's own fields and in its order. The words say what the activity covers."""
    activity, words = activity.strip(), [w.strip() for w in words if w.strip()]
    if problem := _problem(activity, words, keys):
        raise IncompleteStart(problem)
    definition = ActivityDefinition(activity_id="activity", name=activity, in_scope_description=", ".join(words), out_of_scope_description="", seed_keywords=words)
    fields = [
        generated_field(definition, schema_id, 1, key).model_copy(update={"field_id": f"{field_prefix}_{key}"})
        for key in SCHEMA_ORDER if key in keys]
    return DataPointSchema(schema_id=schema_id, name=name, description=f"How a company is involved in {activity}.", fields=fields)
