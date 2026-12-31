"""A project's schema against the newest released version of the schema it was copied from, and taking single changes over
(spec argus-project-screens, decision 10)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Project, ProjectSetup
from arp.domains.argus.projects.rules import highest_registered_version
from arp.domains.argus.projects.schema_copy import copy_field, field_prefix
from arp.domains.argus.projects.store import Conflict, Invalid, NotFound
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldStatus, SchemaRef

# What Design Studio owns of a field, in the order a difference is shown; checks, rules and thresholds are the project's.
PARTS = ("extraction_instructions", "name", "description", "seed_keywords", "exclusion_keywords", "unit", "data_type")


CHANGED_MEANWHILE = "The project's schema changed. Reload and take the changes again."


class FieldDifference(BaseModel):
    source_field_id: str
    name: str
    change: Literal["changed", "added", "removed"]
    project_text: str | None
    source_text: str | None


class SchemaComparison(BaseModel):
    source_schema_id: str
    taken_version: int
    newest_version: int
    same: int
    fields: list[FieldDifference]


class TakeChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    source_field_ids: list[str]


class UseVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int


def _source_id(f: FieldDefinition) -> str:
    """The id that names the same field in the project's copy and in its source, which may be a copy itself."""
    return f.source_field_id or f.field_id


def _text(f: FieldDefinition, part: str) -> str:
    value = getattr(f, part)
    return ", ".join(value) if isinstance(value, list) else str(value or "")


def _difference(source_id: str, own: FieldDefinition | None, source: FieldDefinition | None) -> FieldDifference | None:
    if own is None:
        return FieldDifference(source_field_id=source_id, name=source.name, change="added", project_text=None, source_text=source.extraction_instructions)
    if source is None:
        return FieldDifference(source_field_id=source_id, name=own.name, change="removed", project_text=own.extraction_instructions, source_text=None)
    part = next((p for p in PARTS if getattr(own, p) != getattr(source, p)), None)
    if part is None:
        return None
    return FieldDifference(source_field_id=source_id, name=own.name, change="changed", project_text=_text(own, part), source_text=_text(source, part))


def _differences(own: DataPointSchema, source: DataPointSchema) -> list[FieldDifference]:
    own_by, source_by = ({_source_id(f): f for f in s.fields} for s in (own, source))
    found = (_difference(i, own_by.get(i), source_by.get(i)) for i in dict.fromkeys([*own_by, *source_by]))
    return [d for d in found if d]


def _schemas(project: Project, registry: SchemaRegistry) -> tuple[DataPointSchema, DataPointSchema]:
    """The project's schema and the newest released version of its source."""
    if project.schema_ref is None or project.source_schema_ref is None:
        raise Conflict("Copy a schema first.")
    try:
        source = registry.latest_released(project.source_schema_ref.schema_id)
    except KeyError:
        raise NotFound("The schema this project was copied from no longer exists.") from None
    return registry.get(project.schema_ref.schema_id, project.schema_ref.version), source


def compare(project: Project) -> SchemaComparison:
    own, source = _schemas(project, SchemaRegistry())
    found = _differences(own, source)
    return SchemaComparison(
        source_schema_id=source.schema_id, taken_version=project.source_schema_ref.version, newest_version=source.version,
        same=len(own.fields) - sum(d.change != "added" for d in found), fields=found)


# --- taking changes over ---------------------------------------------------------------------------------------------


def _own_ids(project_id: str, own: DataPointSchema, source: DataPointSchema) -> Callable[[str], str]:
    """Source field id -> the id that field has, or would get, in the project's schema."""
    existing = {_source_id(f): f.field_id for f in own.fields}
    ids = {f.field_id: existing.get(_source_id(f), field_prefix(project_id) + f.field_id) for f in source.fields}
    return lambda field_id: ids.get(field_id, field_id)


def _next_version(f: FieldDefinition) -> FieldDefinition:
    return f.model_copy(update={"version": highest_registered_version(f.field_id, 0) + 1, "status": FieldStatus.DRAFT, "effective_from": None})


def _check_references(fields: list[FieldDefinition], own: DataPointSchema, on_offer: dict[str, str]) -> None:
    """No field may read one that is not there: neither one that was just removed nor an added one nobody chose.
    `on_offer`: the names of the source's fields by the id they have in the project."""
    have, removed = {f.field_id for f in fields}, {f.field_id: f.name for f in own.fields}
    for f in fields:
        for ref in DataPointSchema.references(f):
            if ref in have:
                continue
            if ref in removed:
                raise Invalid(f"{removed[ref]} is still used by {f.name}.")
            if ref in on_offer:
                raise Invalid(f"Take {on_offer[ref]} too.")


def _merged(project_id: str, own: DataPointSchema, source: DataPointSchema, chosen: set[str]) -> DataPointSchema:
    """The project's schema with the chosen differences: changed fields take the source's texts and keep the project's
    checks, added ones come whole, removed ones leave."""
    new_id = _own_ids(project_id, own, source)
    source_by, own_ids = {_source_id(f): f for f in source.fields}, {_source_id(f) for f in own.fields}
    fields = []
    for f in own.fields:
        i = _source_id(f)
        if i not in chosen:
            fields.append(f)
        elif i in source_by:
            fields.append(_next_version(f.model_copy(update={p: getattr(source_by[i], p) for p in PARTS})))
    fields += [_next_version(copy_field(f, new_id)) for i, f in source_by.items() if i in chosen and i not in own_ids]
    _check_references(fields, own, {new_id(f.field_id): f.name for f in source.fields})
    try:
        return DataPointSchema.model_validate({**own.model_dump(mode="json"), "fields": [f.model_dump(mode="json") for f in fields]})
    except ValidationError as exc:
        raise Invalid(exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc


def _release(registry: SchemaRegistry, merged: DataPointSchema, source: DataPointSchema, chosen: set[str], by: str) -> DataPointSchema:
    """The merged schema as a released version; a taken field has passed its first audit when the source's field has."""
    try:
        saved = registry.save(merged)
        released = registry.release(saved.schema_id, saved.version, released_by=by)
    except ValueError as exc:  # someone released the same next version of a field in between
        raise Conflict(CHANGED_MEANWHILE) from exc
    source_by = {_source_id(f): f for f in source.fields}
    taken = [(f, source_by[_source_id(f)]) for f in released.fields if _source_id(f) in chosen]
    qualities = registry.qualities({(s.field_id, s.version) for _, s in taken})
    for f, s in taken:
        if qualities[(s.field_id, s.version)].first_audit_passed:
            registry.record_first_audit(f.field_id, f.version, f"copied from {source.schema_id}")
    return released


def take(project_id: str, body: TakeChanges, by: str) -> Project:
    """The next released version of the project's schema with the chosen changes. The others stay on offer."""
    project = store.get_project(project_id)
    registry = SchemaRegistry()
    own, source = _schemas(project, registry)
    if body.version != source.version:
        raise Conflict("Design Studio has a newer version.")
    chosen = set(body.source_field_ids)
    if chosen - {d.source_field_id for d in _differences(own, source)}:
        raise Invalid("Unknown field.")
    ref = project.schema_ref
    if chosen:
        released = _release(registry, _merged(project_id, own, source, chosen), source, chosen, by)
        ref = SchemaRef(schema_id=released.schema_id, version=released.version)
        gone = _gone(own, released)
    else:
        gone = set()
    return _move(project, ref, gone, by, source=SchemaRef(schema_id=source.schema_id, version=source.version))


def use_version(project_id: str, body: UseVersion, by: str) -> Project:
    """The project reads by another released version of its own schema from now on."""
    project = store.get_project(project_id)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    registry = SchemaRegistry()
    own = registry.get(project.schema_ref.schema_id, project.schema_ref.version)
    try:
        chosen = registry.get(own.schema_id, body.version)
    except KeyError as exc:
        raise NotFound("Unknown version.") from exc
    if not chosen.release_flag:
        raise Invalid("This version is not released.")
    return _move(project, SchemaRef(schema_id=chosen.schema_id, version=chosen.version), _gone(own, chosen), by)


def _gone(before: DataPointSchema, after: DataPointSchema) -> set[str]:
    return {f.field_id for f in before.fields} - {f.field_id for f in after.fields}


def _move(project: Project, ref: SchemaRef, gone: set[str], by: str, source: SchemaRef | None = None) -> Project:
    """The project on the schema version `ref`; its own settings forget the fields that are `gone`."""

    def unchanged(current: Project) -> None:
        if (current.schema_ref, current.review) != (project.schema_ref, project.review):
            raise Conflict(CHANGED_MEANWHILE)

    def without_gone(setup: ProjectSetup) -> ProjectSetup:
        return setup.model_copy(update={"revenue_share_fields": {t: f for t, f in setup.revenue_share_fields.items() if f not in gone}})

    review = project.review.model_copy(update={"always_review_fields": [i for i in project.review.always_review_fields if i not in gone]})
    return store.update_project(
        project.project_id, by, schema_ref=ref, source_schema_ref=source, review=review,
        setup=without_gone if gone else None, require=unchanged)
