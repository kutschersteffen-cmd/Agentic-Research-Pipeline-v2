"""What two versions of an extraction schema have in common (spec schema-workbench-a, slice 1): which fields a version added,
removed or changed, and the field versions a saved draft gets. Takes schemas and returns data; the reads and writes are
`arp.db.fields.SchemaRegistry`'s."""

from __future__ import annotations

from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldStatus

FIELD_LIFECYCLE = {"status", "version", "effective_from"}  # where a field is in its life, not what it says


def _same(a: FieldDefinition, b: FieldDefinition) -> bool:
    return all(getattr(a, k) == getattr(b, k) for k in FieldDefinition.model_fields if k not in FIELD_LIFECYCLE)


def field_changes(previous: DataPointSchema | None, current: DataPointSchema) -> dict[str, int]:
    """How many fields `current` added, removed and changed against `previous`; all zero for a first version."""
    if previous is None:
        return {"added": 0, "removed": 0, "changed": 0}
    before = {f.field_id: f for f in previous.fields}
    kept = [f for f in current.fields if f.field_id in before]
    return {
        "added": len(current.fields) - len(kept),
        "removed": len(before) - len(kept),
        "changed": sum(not _same(before[f.field_id], f) for f in kept),
    }


def version_rows(versions: list[DataPointSchema]) -> list[dict]:
    """One row per version, newest first; `versions` come oldest first. `current` is the latest released one."""
    current = max((v.version for v in versions if v.release_flag), default=None)
    rows = [
        {
            "version": v.version, "state": "released" if v.release_flag else "draft", "current": v.version == current,
            "field_count": len(v.fields), **field_changes(previous, v), "released_at": v.released_at, "released_by": v.released_by,
        }
        for previous, v in zip([None, *versions], versions, strict=False)
    ]
    return rows[::-1]


def with_field_versions(
    draft: DataPointSchema, previous: DataPointSchema | None, stored: DataPointSchema, highest: dict[str, tuple[int, int]]
) -> DataPointSchema:
    """`draft` with the field versions the register gives it. `previous` is the schema version before the one being
    written, `stored` the latest stored one, `highest` the highest stored and the highest released version per field id.
    A field is raised once per schema version, however often its draft is saved, and always
    above every released version, whose content must not change."""
    before = {f.field_id: f for f in previous.fields} if previous else {}
    replaced = {f.field_id: f.version for f in stored.fields}

    def numbered(f: FieldDefinition) -> FieldDefinition:
        was = before.get(f.field_id)
        if was is not None and _same(was, f):
            return was
        in_use, released = highest.get(f.field_id, (0, 0))
        version = was.version + 1 if was is not None else replaced.get(f.field_id, in_use + 1)
        return f.model_copy(update={"version": max(version, released + 1), "status": FieldStatus.DRAFT, "effective_from": None})

    return draft.model_copy(update={"fields": [numbered(f) for f in draft.fields]})
