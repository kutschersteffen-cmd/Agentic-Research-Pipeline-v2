"""A project's rules: the checks, auto-accept thresholds and typed rules inside its own copy of a schema, and the review
rules next to it (spec argus-projects, "Rules save"). `apply_rules` is the pure part, shared with the workbench's draft."""

from __future__ import annotations

from typing import Any, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Project, ReviewRules
from arp.domains.argus.projects.store import Conflict, Invalid
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldStatus, SchemaRef
from arp.schemas.object_types import ObjectType, Query
from arp.schemas.rules import FieldRule

CHANGEABLE = ("check_config", "auto_accept_min", "rules")
WORDING = ("description", "extraction_instructions")  # what the model reads: a changed one needs a new first audit


class FieldChange(BaseModel):
    """What the rules save may change on one field. A key that is null keeps the field's value; the given keys of
    `check_config` are merged over the stored ones, and a null inside it clears that key."""

    model_config = ConfigDict(extra="forbid")

    check_config: dict[str, Any] | None = None
    auto_accept_min: float | None = Field(default=None, ge=0, le=1)
    rules: list[FieldRule] | None = None


class FieldWording(FieldChange):
    """What the workbench may also change on one field: the words the model reads."""

    description: str | None = Field(default=None, min_length=1, max_length=2000)
    extraction_instructions: str | None = Field(default=None, max_length=4000)


class ObjectTypeChange(BaseModel):
    """What may change on how an object type is searched and explained; a null key keeps its value."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, min_length=1, max_length=2000)
    search_queries: list[Query] | None = Field(default=None, min_length=1, max_length=8)
    max_pages: int | None = Field(default=None, ge=1, le=20)
    page_words: list[Query] | None = Field(default=None, max_length=60)


class RulesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: dict[str, FieldChange]


class DraftRules(BaseModel):
    """The rules of a workbench candidate: every change a proposal of the calibration can make to the schema."""

    model_config = ConfigDict(extra="forbid")

    fields: dict[str, FieldWording] = Field(default_factory=dict)
    object_types: dict[str, ObjectTypeChange] = Field(default_factory=dict)


REFERENCES = ("part_of", "sum_of", "le_of", "sum_target_field", "ratio_of")


def _cleared(key: str) -> Any:
    """What a null inside `check_config` sets: null where the key allows it, else the key's default."""
    info = CheckConfig.model_fields[key]
    return None if type(None) in get_args(info.annotation) else info.get_default(call_default_factory=True)


def _merged_check_config(stored: CheckConfig, given: dict[str, Any], field_id: str, schema_ids: set[str]) -> CheckConfig:
    unknown = sorted(set(given) - set(CheckConfig.model_fields))
    if unknown:
        raise Invalid(f"{field_id}: unknown check_config keys: {', '.join(unknown)}.")
    try:
        merged = CheckConfig.model_validate({**stored.model_dump(), **{k: _cleared(k) if v is None else v for k, v in given.items()}})
    except ValidationError as exc:
        raise Invalid(f"{field_id}: {exc.errors()[0]['msg']}") from exc
    for key in REFERENCES:
        value = getattr(merged, key)
        missing = [i for i in ([value] if isinstance(value, str) else value or []) if i not in schema_ids]
        if missing:
            raise Invalid(f"{field_id}: {key} names {', '.join(missing)}, which the schema does not have.")
    return merged


def highest_registered_version(field_id: str, base: int) -> int:
    """The highest version the registry holds for this field, an abandoned draft's included, so a new version never
    reuses a number that already names other content."""
    with transaction() as session:
        top = session.scalar(select(func.max(m.FieldDefinition.version)).where(m.FieldDefinition.field_id == field_id))
    return max(top or 0, base)


def _given(change: Any) -> dict:
    return change.model_dump() if isinstance(change, FieldChange) else change


def _object_types(schema: DataPointSchema, changes: dict[str, ObjectTypeChange]) -> list[ObjectType]:
    unknown = sorted(set(changes) - {t.type_id for t in schema.object_types})
    if unknown:
        raise Invalid(f"The schema has no object type {', '.join(unknown)}.")
    return [t.model_copy(update=changes[t.type_id].model_dump(exclude_none=True)) if t.type_id in changes else t for t in schema.object_types]


def apply_rules(schema: DataPointSchema, fields: dict[str, Any], object_types: dict[str, ObjectTypeChange] | None = None) -> DataPointSchema:
    """`schema` with the changes of `fields` (field_id -> `FieldWording`, `FieldChange` or its dict). A field that ends up different gets
    the next free `version` (above every version the registry holds for it) and status draft, and so does every field of a changed
    object type; every other field and the schema's own keys stay as they are. Raises `Invalid` for an
    unknown field id, a bad value, a rule id that repeats or a rule that reads a field the schema does not have."""
    by_id = {f.field_id: f for f in schema.fields}
    unknown = [i for i in fields if i not in by_id]
    if unknown:
        raise Invalid(f"The schema has no field {', '.join(unknown)}.")
    types = _object_types(schema, object_types or {})
    changed_types = {new.type_id for old, new in zip(schema.object_types, types, strict=True) if new != old}
    out = []
    for f in schema.fields:
        try:
            change = FieldWording.model_validate(_given(fields[f.field_id])) if f.field_id in fields else FieldWording()
        except ValidationError as exc:
            raise Invalid(f"{f.field_id}: {exc.errors()[0]['msg']}") from exc
        update: dict[str, Any] = {}
        if change.check_config is not None:
            update["check_config"] = _merged_check_config(f.check_config, change.check_config, f.field_id, set(by_id))
        if change.auto_accept_min is not None:
            update["auto_accept_min"] = change.auto_accept_min
        if change.rules is not None:
            update["rules"] = change.rules
        update |= {k: text for k in WORDING if (text := getattr(change, k)) is not None}
        new = f.with_rules_replaced(**update)
        if new.model_dump(mode="json") != f.model_dump(mode="json") or f.object_type in changed_types:
            new = new.model_copy(update={"version": highest_registered_version(f.field_id, f.version) + 1, "status": FieldStatus.DRAFT, "effective_from": None})
        out.append(new)
    try:
        return DataPointSchema.model_validate({**schema.model_dump(mode="json"), "fields": [f.model_dump(mode="json") for f in out],
                                               **({"object_types": [t.model_dump(mode="json") for t in types]} if types else {})})
    except ValidationError as exc:
        raise Invalid(exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc


def changed_fields(before: DataPointSchema, after: DataPointSchema) -> list[str]:
    """The field ids whose version `apply_rules` raised."""
    old = {f.field_id: f.version for f in before.fields}
    return [f.field_id for f in after.fields if f.version != old[f.field_id]]


def _asks(kind: ObjectType) -> dict:
    """What a model is told of an object type. More page words only show it more pages."""
    return kind.model_dump(exclude={"page_words"})


def carry_first_audits(registry: SchemaRegistry, before: DataPointSchema, after: DataPointSchema, audited_by: str) -> None:
    """A changed field keeps the first audit its previous version passed: the rules are the project's own. Not a field whose
    wording or object type changed: the model may read other values now."""
    old, new = ({f.field_id: f for f in s.fields} for s in (before, after))
    types = {t.type_id: t for t in before.object_types}
    reads_other = {t.type_id for t in after.object_types if (old_type := types.get(t.type_id)) is None or _asks(old_type) != _asks(t)}
    changed = [i for i in changed_fields(before, after)
               if new[i].object_type not in reads_other and all(getattr(new[i], k) == getattr(old[i], k) for k in WORDING)]
    qualities = registry.qualities({(i, old[i].version) for i in changed})
    for field_id in changed:
        prev = old[field_id]
        if qualities[(field_id, prev.version)].first_audit_passed:
            registry.record_first_audit(field_id, next(f.version for f in after.fields if f.field_id == field_id), audited_by)


def release_rules(ref: SchemaRef, body: RulesBody | DraftRules, by: str) -> SchemaRef | None:
    """The next version of the schema `ref` names, with the changes, released with the audits carried over; its ref, or
    None when nothing changed."""
    registry = SchemaRegistry()
    base = registry.get(ref.schema_id, ref.version)
    changed = apply_rules(base, body.fields, body.object_types if isinstance(body, DraftRules) else None)
    if not changed_fields(base, changed):
        return None
    saved = registry.save(changed)
    released = registry.release(saved.schema_id, saved.version, released_by=by)
    carry_first_audits(registry, base, released, f"{by} (rules edit)")
    return ref.model_copy(update={"version": released.version})


def save_rules(project_id: str, by: str, body: RulesBody | DraftRules) -> Project:
    """The next version of the project's schema with the changes, released, audits carried over, `schema_ref` moved to
    it and `rev` raised by 1. Nothing changed: the project is returned as it is."""
    project = store.get_project(project_id)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    ref = release_rules(project.schema_ref, body, by)
    if ref is None:
        return project

    def still_based_on_base(current: Project) -> None:  # a concurrent save moved the schema: refuse, do not overwrite
        if current.schema_ref != project.schema_ref:
            raise Conflict("The project's schema changed. Reload and save again.")

    return store.update_project(project_id, by, schema_ref=ref, require=still_based_on_base)


def check_review_fields(project: Project, review: ReviewRules) -> None:
    """Every always-reviewed field must be a field of the project's schema."""
    if not review.always_review_fields:
        return
    ids = set() if project.schema_ref is None else {
        f.field_id for f in SchemaRegistry().get(project.schema_ref.schema_id, project.schema_ref.version).fields}
    unknown = [i for i in review.always_review_fields if i not in ids]
    if unknown:
        raise Invalid(f"The project's schema has no field {', '.join(unknown)}.")


def save_review_rules(project_id: str, by: str, review: ReviewRules) -> Project:
    """Replaces the project's review rules; `rev` rises by 1 when they differ."""
    check_review_fields(store.get_project(project_id), review)
    return store.update_project(project_id, by, review=review, require=lambda p: check_review_fields(p, review))
