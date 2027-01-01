"""Field registry (spec §2.2) and the table-backed SchemaRegistry.

Every stored value points at a `field_id`; ids are never reissued, so a retired field keeps its id."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from sqlalchemy import cast, delete, func, select, text, tuple_
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.orm import Session

from arp.core.errors import ClientInputError
from arp.db import models as m
from arp.db.field_ensure import (
    ensure_extracted_field,  # noqa: F401  (re-exported)
    ensure_extracted_fields,
)
from arp.db.schema_versions import FIELD_LIFECYCLE, version_rows, with_field_versions
from arp.db.session import transaction
from arp.schemas.common import now_iso
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldQuality, FieldStatus
from arp.schemas.schema_template import template_problem

_REGISTRY_LOCK = 7243001  # pg_advisory_xact_lock key serialising schema saves/releases


class FieldIdCollision(ClientInputError):
    """Two different provider codes normalise to the same field_id."""


class UnreleasedFieldError(ClientInputError):
    """A run was asked for on a schema that is not released."""


class ReleaseRefused(ClientInputError):
    """The version is not ready to be released."""

    status_code = 422


class SchemaVersionConflict(ClientInputError):
    """The schema changed after its editor opened the draft."""


class FieldVersionError(ClientInputError):
    """A released field's content changed without a higher field version."""


def normalise_metric_code(code: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", code.lower()).strip("_")


def provider_field_id(source_slug: str, code: str) -> str:
    return f"prov:{source_slug}:{normalise_metric_code(code)}"


def register_provider_field(
    session: Session, source_id: int, provider_code: str, *, name: str, unit: str | None, data_type: str,
    definition: dict | None = None,
) -> str:
    code = session.scalar(
        select(m.ProviderMetricCode).where(
            m.ProviderMetricCode.source_id == source_id, m.ProviderMetricCode.provider_code == provider_code
        )
    )
    if code:  # also when the field is retired: ids are never reissued
        return code.field_id
    field_id = provider_field_id(session.get(m.DataSource, source_id).slug, provider_code)
    if session.get(m.Field, field_id):
        owner = session.scalar(select(m.ProviderMetricCode).where(m.ProviderMetricCode.field_id == field_id))
        raise FieldIdCollision(f"{provider_code!r} normalises to {field_id!r}, owned by {owner.provider_code!r}" if owner else field_id)
    session.add(m.Field(field_id=field_id, kind=m.FieldKind.PROVIDER, source_id=source_id))
    session.flush()
    session.add(m.FieldDefinition(
        field_id=field_id, version=1, name=name, data_type=data_type, unit=unit, definition={"provider_code": provider_code, **(definition or {})}
    ))
    session.add(m.ProviderMetricCode(source_id=source_id, provider_code=provider_code, field_id=field_id))
    session.flush()
    return field_id


def retire_field(session: Session, field_id: str) -> None:
    field = session.get(m.Field, field_id)
    if field is None:
        raise KeyError(field_id)
    if field.retired_at is None:
        field.retired_at = datetime.now(UTC)


_UNRELEASED = {"release_flag": False, "released_by": None, "released_at": None}


def _content(schema: DataPointSchema) -> dict:
    """Everything a reader of the data could notice: the fields minus their
    lifecycle bookkeeping, plus the schema's name and description."""
    content = {
        "name": schema.name,
        "description": schema.description,
        "fields": [f.model_dump(mode="json", exclude=FIELD_LIFECYCLE) for f in schema.fields],
    }
    if schema.default_applicability is not None:
        content["default_applicability"] = schema.default_applicability.model_dump(mode="json")
    if schema.object_types:
        content["object_types"] = [t.model_dump(mode="json") for t in schema.object_types]
    return content


def same_content(a: DataPointSchema, b: DataPointSchema) -> bool:
    """Whether two schemas hold the same content, whatever their version numbers and release state are."""
    return _content(a) == _content(b)


def _released_rows(s: Session, schema: DataPointSchema) -> dict[tuple[str, int], m.FieldDefinition]:
    keys = {(f.field_id, f.version) for f in schema.fields}
    return {(r.field_id, r.version): r for r in s.scalars(
        select(m.FieldDefinition).where(tuple_(m.FieldDefinition.field_id, m.FieldDefinition.version).in_(keys),
                                        m.FieldDefinition.released_at.is_not(None)))}


def _dates_released(s: Session, fields: list[FieldDefinition]) -> bool:
    """Whether a released schema already carries all of `fields` with these dates: an older release dated a shared field anew."""
    dated = [{"field_id": f.field_id, "version": f.version, "effective_from": f.effective_from} for f in fields]
    return bool(s.scalar(select(m.DataSchema.schema_id).where(
        m.DataSchema.release_flag.is_(True), m.DataSchema.body.contains({"fields": dated})).limit(1)))


def _check_released_rows(s: Session, schema: DataPointSchema) -> None:
    """A field version that was ever released is immutable, whichever schema version carries it."""
    stored = _released_rows(s, schema)
    other_date = []
    for f in schema.fields:
        row = stored.get((f.field_id, f.version))
        if row is None:
            continue
        inc = f.model_dump(mode="json")
        kept = FieldDefinition.model_validate(row.definition).model_dump(mode="json")  # keys added since release take their default
        same = (
            (row.name, row.data_type, row.unit) == (f.name, str(f.data_type.value), f.unit)
            and {k: v for k, v in inc.items() if k not in FIELD_LIFECYCLE}
            == {k: v for k, v in kept.items() if k not in FIELD_LIFECYCLE}
        )
        if not same:
            raise _released_change(f)
        if f.effective_from and f.effective_from != row.effective_from.isoformat():
            other_date.append(f)
    if other_date and not _dates_released(s, other_date):
        raise _released_change(other_date[0])


def _released_change(f: FieldDefinition) -> FieldVersionError:
    return FieldVersionError(f"Field {f.field_id} ({f.name}) v{f.version} is released; changing it needs a higher field version.")


def _used_by_a_run(s: Session, schema: DataPointSchema) -> bool:
    ref = f"{schema.schema_id}:v{schema.version}"
    return s.scalar(select(m.Run.run_id).where(m.Run.params["schema_version"].astext == ref).limit(1)) is not None


def _highest_versions(s: Session, schema: DataPointSchema) -> dict[str, tuple[int, int]]:
    """The highest stored and the highest released version (0: none) of each field id of `schema` that is stored."""
    version = m.FieldDefinition.version
    rows = s.execute(select(m.FieldDefinition.field_id, func.max(version), func.max(version).filter(m.FieldDefinition.released_at.is_not(None)))
                     .where(m.FieldDefinition.field_id.in_([f.field_id for f in schema.fields])).group_by(m.FieldDefinition.field_id))
    return {field_id: (stored, released or 0) for field_id, stored, released in rows}


class SchemaRegistry:
    """Versioned DataPointSchemas in `data_schemas` (full dump in `body`), their fields registered in
    `fields`/`field_definitions`. `release` only flips status flags; only `save_draft` rewrites a version's content, and only
    of a draft no run has used."""

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    def _row(self, s: Session, schema_id: str, version: int | None) -> m.DataSchema:
        if version is None:
            row = s.scalar(
                select(m.DataSchema).where(m.DataSchema.schema_id == schema_id).order_by(m.DataSchema.version.desc()).limit(1)
            )
            if row is None:
                raise KeyError(schema_id)
            return row
        row = s.get(m.DataSchema, (schema_id, int(version)))
        if row is None:
            raise KeyError(f"{schema_id} v{version}")
        return row

    @staticmethod
    def _write(s: Session, schema: DataPointSchema) -> dict[tuple[str, int], m.FieldDefinition]:
        row = s.get(m.DataSchema, (schema.schema_id, schema.version))
        if row is None:
            row = m.DataSchema(schema_id=schema.schema_id, version=schema.version)
            s.add(row)
        row.name, row.release_flag, row.body = schema.name, schema.release_flag, schema.model_dump(mode="json")
        row.saved_at = datetime.now(UTC)
        row.released_by = schema.released_by
        row.released_at = datetime.now(UTC) if schema.released_at else None
        s.flush()
        defs = [
            m.FieldDefinition(field_id=f.field_id, version=f.version, name=f.name, data_type=str(f.data_type.value),
                              unit=f.unit, definition=f.model_dump(mode="json"))
            for f in schema.fields
        ]
        stored = ensure_extracted_fields(s, defs)
        linked = set(s.scalars(select(m.DataSchemaField.field_id).where(
            m.DataSchemaField.schema_id == schema.schema_id, m.DataSchemaField.schema_version == schema.version)))
        for f, fd in zip(schema.fields, defs, strict=True):
            # A draft's content may change without a version bump; a released version cannot (FieldVersionError).
            cur = stored[(f.field_id, f.version)]
            if cur.released_at is None:
                cur.name, cur.data_type, cur.unit, cur.definition = fd.name, fd.data_type, fd.unit, fd.definition
                if f.effective_from:
                    cur.effective_from = date.fromisoformat(f.effective_from)
            if f.field_id not in linked:
                linked.add(f.field_id)
                s.add(m.DataSchemaField(
                    schema_id=schema.schema_id, schema_version=schema.version, field_id=f.field_id, field_version=f.version
                ))
        s.flush()
        return stored

    def get(self, schema_id: str, version: int | None = None) -> DataPointSchema:
        with transaction(self.dsn) as s:
            return DataPointSchema.model_validate(self._row(s, schema_id, version).body)

    def latest_released(self, schema_id: str) -> DataPointSchema:
        """The highest released version."""
        with transaction(self.dsn) as s:
            row = s.scalar(select(m.DataSchema).where(
                m.DataSchema.schema_id == schema_id, m.DataSchema.release_flag.is_(True),
            ).order_by(m.DataSchema.version.desc()).limit(1))
            if row is None:
                raise KeyError(schema_id)
            return DataPointSchema.model_validate(row.body)

    def latest_released_many(self, schema_ids: list[str]) -> dict[str, DataPointSchema]:
        """The highest released version of each id that has one, in one query."""
        with transaction(self.dsn) as s:
            rows = s.scalars(select(m.DataSchema).where(
                m.DataSchema.schema_id.in_(schema_ids), m.DataSchema.release_flag.is_(True),
            ).order_by(m.DataSchema.version)).all()  # ascending: the last row of an id wins
            return {r.schema_id: DataPointSchema.model_validate(r.body) for r in rows}

    def latest_all(self) -> list[DataPointSchema]:
        """The latest version of every schema, in one query."""
        with transaction(self.dsn) as s:
            rows = s.scalars(select(m.DataSchema).where(m.DataSchema.body.is_not(None))
                             .distinct(m.DataSchema.schema_id).order_by(m.DataSchema.schema_id, m.DataSchema.version.desc())).all()
            return [DataPointSchema.model_validate(r.body) for r in rows]

    def list_index(self) -> list[dict]:
        with transaction(self.dsn) as s:
            rows = s.scalars(select(m.DataSchema).where(m.DataSchema.body.is_not(None)).order_by(m.DataSchema.saved_at)).all()
            return [
                {"schema_id": r.schema_id, "version": r.version, "name": r.name, "description": r.body.get("description", ""),
                 "release_flag": r.release_flag, "saved_at": r.saved_at.isoformat(), "field_count": len(r.body.get("fields", []))}
                for r in rows
            ]

    def overview(self) -> list[dict]:
        """One row per schema id: its name, field count, field names and version of the latest version, and the latest
        released version."""
        with transaction(self.dsn) as s:
            rows = s.execute(
                select(m.DataSchema.schema_id, m.DataSchema.version, m.DataSchema.name, m.DataSchema.release_flag,
                       func.jsonb_path_query_array(m.DataSchema.body, cast("$.fields[*].name", JSONPATH)))
                .where(m.DataSchema.body.is_not(None)).order_by(m.DataSchema.schema_id, m.DataSchema.version)
            ).all()
        by_id: dict[str, dict] = {}
        for schema_id, version, name, released, field_names in rows:  # ascending: the last row of an id is its latest
            row = by_id.setdefault(schema_id, {"schema_id": schema_id, "latest_released_version": None})
            row.update(name=name, latest_version=version, field_count=len(field_names), field_names=field_names)
            if released:
                row["latest_released_version"] = version
        return list(by_id.values())

    def save(self, schema: DataPointSchema, *, base_version: int | None = None) -> DataPointSchema:
        """Registers `schema` as a new version (or returns the latest when
        nothing changed). Release metadata (release_flag, released_by,
        released_at) from the caller is always discarded; only `release`
        sets it. A field `status` sent by the caller is stored as-is: the
        run gate also needs the schema's release_flag, which a save can
        never set, so a client-claimed "released" field opens nothing.
        `base_version` is the version the content was made from, 0 for a
        schema that must not exist yet; any other stored version refuses the save.
        """
        with transaction(self.dsn) as s:
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _REGISTRY_LOCK})
            try:
                latest = DataPointSchema.model_validate(self._row(s, schema.schema_id, None).body)
            except KeyError:
                if base_version:
                    raise SchemaVersionConflict("This schema was removed. Reload the workbench.") from None
                _check_released_rows(s, schema)
                first = schema.model_copy(update={"version": 1, **_UNRELEASED})
                self._write(s, first)
                return first
            if base_version is not None and latest.version != base_version:
                if _content(schema) == _content(latest):
                    return latest
                if base_version == 0:
                    raise SchemaVersionConflict(f"A schema with id {schema.schema_id} exists. Choose another name.")
                raise SchemaVersionConflict(f"{latest.name} now has version {latest.version}. Reload before saving.")
            _check_released_rows(s, schema)
            old = {f.field_id: f for f in latest.fields}
            for f in schema.fields:
                prev = old.get(f.field_id)
                if (
                    prev is not None and prev.status == FieldStatus.RELEASED
                    and prev.model_dump(exclude=FIELD_LIFECYCLE) != f.model_dump(exclude=FIELD_LIFECYCLE)
                    and f.version <= prev.version
                ):
                    raise FieldVersionError(
                        f"Field {f.field_id} ({f.name}) is released at v{prev.version}; "
                        f"changing it needs version > {prev.version}."
                    )
            if _content(schema) == _content(latest):
                return latest
            new = schema.model_copy(update={"version": latest.version + 1, **_UNRELEASED})
            self._write(s, new)
            return new

    def versions(self, schema_id: str) -> list[dict]:
        """Every version of the schema with what it changed (`version_rows`), newest first."""
        with transaction(self.dsn) as s:
            bodies = s.scalars(select(m.DataSchema.body).where(m.DataSchema.schema_id == schema_id, m.DataSchema.body.is_not(None))
                               .order_by(m.DataSchema.version)).all()
        if not bodies:
            raise KeyError(schema_id)
        return version_rows([DataPointSchema.model_validate(b) for b in bodies])

    def save_draft(self, base: DataPointSchema, draft: DataPointSchema) -> DataPointSchema:
        """Stores `draft` as the schema's content. `base` is the latest version as the editor loaded it: when the stored one
        differs, nothing is saved. A draft no run has used is replaced and keeps its number; anything else gets the next
        version. The field versions are set here, whatever the caller sent."""
        with transaction(self.dsn) as s:
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _REGISTRY_LOCK})
            latest = DataPointSchema.model_validate(self._row(s, draft.schema_id, None).body)
            if _content(draft) == _content(latest):
                return latest
            if base.version != latest.version or _content(base) != _content(latest):
                raise SchemaVersionConflict(f"{latest.name} was changed since you opened it. Reload before saving.")
            replace = not latest.release_flag and not _used_by_a_run(s, latest)
            if replace:
                previous = self._before(s, latest)
                s.execute(delete(m.DataSchemaField).where(  # `_write` links the fields the new content has
                    m.DataSchemaField.schema_id == latest.schema_id, m.DataSchemaField.schema_version == latest.version))
            else:
                previous = latest
            numbered = with_field_versions(draft, previous, latest, _highest_versions(s, draft))
            saved = numbered.model_copy(update={"version": latest.version + (not replace), "created_at": latest.created_at, **_UNRELEASED})
            _check_released_rows(s, saved)
            self._write(s, saved)
            return saved

    def delete_draft(self, schema_id: str, version: int) -> bool:
        """Deletes a version that is not released and that no run or trial has used; False when it is kept. Its field versions stay registered."""
        with transaction(self.dsn) as s:
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _REGISTRY_LOCK})
            row = s.get(m.DataSchema, (schema_id, int(version)))
            if row is None:
                return False
            schema = DataPointSchema.model_validate(row.body)
            if schema.release_flag or _used_by_a_run(s, schema):
                return False
            s.execute(delete(m.DataSchemaField).where(m.DataSchemaField.schema_id == schema_id, m.DataSchemaField.schema_version == int(version)))
            s.delete(row)
            return True

    def _before(self, s: Session, schema: DataPointSchema) -> DataPointSchema | None:
        """The stored version just below `schema`, None for a first version."""
        body = s.scalar(select(m.DataSchema.body).where(m.DataSchema.schema_id == schema.schema_id, m.DataSchema.version < schema.version)
                        .order_by(m.DataSchema.version.desc()).limit(1))
        return DataPointSchema.model_validate(body) if body else None

    def is_released(self, built: DataPointSchema) -> bool:
        """Whether saving `built` would return a version that is already released, so a run may start with it."""
        try:
            latest = self.get(built.schema_id)
        except KeyError:
            return False
        return latest.release_flag and _content(built) == _content(latest)

    def release_builtin(self, built: DataPointSchema, released_by: str) -> tuple[DataPointSchema, bool]:
        """Saves and releases a schema the code ships, unless its content equals the latest released version.
        Returns that version and whether it was just released; an analyst draft above it stays as it is."""
        try:
            released = self.latest_released(built.schema_id)
        except KeyError:
            released = None
        if released is not None and _content(built) == _content(released):
            return released, False
        saved = self.save(built)
        return self.release(saved.schema_id, saved.version, released_by=released_by), True

    def changed_since(self, read: DataPointSchema) -> bool:
        """Whether the stored version `read` was read from has other content now. Waits for a save that is under way."""
        with transaction(self.dsn) as s:
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _REGISTRY_LOCK})
            return _content(DataPointSchema.model_validate(self._row(s, read.schema_id, read.version).body)) != _content(read)

    def release(self, schema_id: str, version: int, released_by: str | None = None, *, expected: DataPointSchema | None = None,
                filled: bool = False) -> DataPointSchema:
        """Releases the version; with `expected`, the content the person saw, only when that is what is stored; with `filled`, only when no
        field misses an entry of the schema template."""
        with transaction(self.dsn) as s:
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _REGISTRY_LOCK})
            schema = DataPointSchema.model_validate(self._row(s, schema_id, version).body)
            if expected is not None and _content(expected) != _content(schema):
                raise SchemaVersionConflict(f"{schema.name} was changed since you opened it. Reload before releasing.")
            if problem := schema.release_problem():
                raise ReleaseRefused(problem)
            if filled and (problem := template_problem(schema)):
                raise ReleaseRefused(problem)
            today = date.today()
            since = {key: row.effective_from for key, row in _released_rows(s, schema).items()}  # another schema released the field first
            fields = [
                f.model_copy(update={"status": FieldStatus.RELEASED,
                                     "effective_from": f.effective_from or since.get((f.field_id, f.version), today).isoformat()})
                if f.status == FieldStatus.DRAFT else f
                for f in schema.fields
            ]
            released = schema.model_copy(
                update={"fields": fields, "release_flag": True, "released_by": released_by, "released_at": now_iso()}
            )
            rows = self._write(s, released)
            now = datetime.now(UTC)
            for f in released.fields:
                row = rows[(f.field_id, f.version)]
                if row.released_at is None:
                    row.released_at = now
            return released

    def quality(self, field_id: str, version: int) -> FieldQuality:
        with transaction(self.dsn) as s:
            row = s.get(m.FieldDefinition, (field_id, int(version)))
            if row is not None and row.quality:
                return FieldQuality.model_validate(row.quality)
        return FieldQuality(field_id=field_id, version=int(version))

    def qualities(self, keys: set[tuple[str, int]]) -> dict[tuple[str, int], FieldQuality]:
        """`quality` of each (field_id, version) in `keys`, in one read."""
        if not keys:
            return {}
        with transaction(self.dsn) as s:
            rows = s.execute(select(m.FieldDefinition.field_id, m.FieldDefinition.version, m.FieldDefinition.quality).where(
                tuple_(m.FieldDefinition.field_id, m.FieldDefinition.version).in_(keys), m.FieldDefinition.quality.is_not(None))).all()
        found = {(f, v): FieldQuality.model_validate(q) for f, v, q in rows}
        return {(f, v): found.get((f, v)) or FieldQuality(field_id=f, version=v) for f, v in keys}

    def record_first_audit(self, field_id: str, version: int, audited_by: str) -> FieldQuality:
        with transaction(self.dsn) as s:
            # Drafts are auditable (trial runs), but an unregistered field version is not.
            row = s.get(m.FieldDefinition, (field_id, int(version)), with_for_update=True)
            if row is None:
                raise KeyError(f"{field_id} v{version}")
            q = FieldQuality(
                field_id=field_id, version=int(version), first_audit_passed=True,
                audited_by=audited_by, audited_at=now_iso(),
            )
            row.quality = q.model_dump(mode="json")
            return q
