"""Registers an extracted field. Its own module (not `fields.py`, which needs the database session) so that
`arp.db.observations` can use it without pulling the session into the import cycle with `arp.db.companies`."""

from __future__ import annotations

import re

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from arp.db import models as m

_EXTRACTED_ID = re.compile(r"[a-z][a-z0-9_]*|theme:[^:\s]+|vote:[^:\s]+:[^:\s]+|vote_decision:[^:\s]+:[^:\s]+")


def ensure_extracted_field(session: Session, field_id: str, definition: m.FieldDefinition) -> None:
    """Inserts the `Field` and this definition version if missing; a version that exists is left as is."""
    field = session.get(m.Field, field_id)
    if field is None:
        if not _EXTRACTED_ID.fullmatch(field_id):
            raise ValueError(f"invalid field_id {field_id!r}")
        session.add(m.Field(field_id=field_id, kind=m.FieldKind.EXTRACTED))
        session.flush()
    elif field.retired_at is not None:
        raise ValueError(f"field {field_id!r} is retired")
    elif field.kind != m.FieldKind.EXTRACTED:
        raise ValueError(f"field {field_id!r} is not an extracted field")
    if session.get(m.FieldDefinition, (field_id, definition.version)) is None:
        definition.field_id = field_id
        session.add(definition)
        session.flush()


def ensure_extracted_fields(session: Session, definitions: list[m.FieldDefinition]) -> dict[tuple[str, int], m.FieldDefinition]:
    """`ensure_extracted_field` for many definitions in two reads and two flushes (one per field was ~5 s for a
    600-field schema). Returns the stored row of every (field_id, version), the new ones included."""
    if not definitions:
        return {}
    ids = {d.field_id for d in definitions}
    fields = {f.field_id: f for f in session.scalars(select(m.Field).where(m.Field.field_id.in_(ids)))}
    for field_id in sorted(ids - fields.keys()):
        if not _EXTRACTED_ID.fullmatch(field_id):
            raise ValueError(f"invalid field_id {field_id!r}")
        session.add(m.Field(field_id=field_id, kind=m.FieldKind.EXTRACTED))
    for field in fields.values():
        if field.retired_at is not None:
            raise ValueError(f"field {field.field_id!r} is retired")
        if field.kind != m.FieldKind.EXTRACTED:
            raise ValueError(f"field {field.field_id!r} is not an extracted field")
    session.flush()  # the fields before their definitions (foreign key)
    keys = {(d.field_id, d.version) for d in definitions}
    stored = {(r.field_id, r.version): r for r in session.scalars(
        select(m.FieldDefinition).where(tuple_(m.FieldDefinition.field_id, m.FieldDefinition.version).in_(keys)))}
    for d in definitions:
        if (d.field_id, d.version) not in stored:
            stored[(d.field_id, d.version)] = d
            session.add(d)
    session.flush()
    return stored
