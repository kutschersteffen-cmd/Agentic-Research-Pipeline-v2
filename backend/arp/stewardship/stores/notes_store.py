"""Postgres repository for stewardship analyst notes (``stw_notes``)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.stewardship.stores._common import (
    advisory_lock,
    check_actor_not_model,
    fmt_ts,
    parse_ts,
    resolve_company_uuid,
    resolve_dsn,
)
from arp.storage.stewardship_models import StwNoteModel

MAX = 2000
PREVIEW = 120


class PostgresNoteStore:
    """Append-only Postgres store for stewardship notes."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    def add(
        self,
        company_id: str,
        text: str,
        by: str,
        scope: str,
        *,
        note_id: str | None = None,
        created_at: datetime | None = None,
        engagement_id: str | None = None,
        source: str = "app",
        external_id: str | None = None,
    ) -> dict:
        cleaned_text = text.strip()
        if not 1 <= len(cleaned_text) <= MAX:
            raise ValueError("A note needs 1 to 2,000 characters")
        actor = check_actor_not_model(by, error_msg="A note needs an author")
        ts = parse_ts(created_at)
        nid = note_id or new_id("note")
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_notes:{company_id}")
            seq = int(session.scalar(select(func.count()).select_from(StwNoteModel)) or 0) + 1
            session.add(
                StwNoteModel(
                    note_id=nid,
                    source=source,
                    external_id=external_id,
                    company_uuid=resolve_company_uuid(session, company_id),
                    legacy_company_id=company_id,
                    engagement_id=engagement_id,
                    text=cleaned_text,
                    author_id=actor,
                    scope=scope or "house",
                    created_at=ts,
                    extension_metadata={"seq": seq},
                )
            )
        return {
            "note_id": nid,
            "company_id": company_id,
            "text": cleaned_text,
            "by": actor,
            "at": fmt_ts(ts),
            "scope": scope or "house",
        }

    def notes(self, company_id: str) -> list[dict]:
        """The company's notes, most recently appended first."""
        try:
            parsed_uuid = uuid.UUID(company_id)
        except ValueError:
            parsed_uuid = None
        with transaction(self.dsn) as session:
            cond = (
                or_(StwNoteModel.legacy_company_id == company_id, StwNoteModel.company_uuid == parsed_uuid)
                if parsed_uuid is not None
                else (StwNoteModel.legacy_company_id == company_id)
            )
            rows = list(session.scalars(select(StwNoteModel).where(cond)).all())
            rows.sort(
                key=lambda r: (
                    parse_ts(r.created_at),
                    int((r.extension_metadata or {}).get("seq", 0)),
                    r.note_id,
                ),
                reverse=True,
            )
            return [
                {
                    "note_id": r.note_id,
                    "company_id": r.legacy_company_id,
                    "text": r.text,
                    "by": r.author_id,
                    "at": fmt_ts(r.created_at),
                    "scope": r.scope,
                }
                for r in rows
            ]

    def summary(self) -> dict[str, dict]:
        """company_id -> {"count", "latest": {"text" (first 120 chars), "by", "at"}}."""
        with transaction(self.dsn) as session:
            rows = list(session.scalars(select(StwNoteModel)).all())
            rows.sort(
                key=lambda r: (
                    parse_ts(r.created_at),
                    int((r.extension_metadata or {}).get("seq", 0)),
                    r.note_id,
                )
            )
            out: dict[str, dict] = {}
            for r in rows:
                s = out.setdefault(r.legacy_company_id, {"count": 0})
                s["count"] += 1
                s["latest"] = {"text": r.text[:PREVIEW], "by": r.author_id, "at": fmt_ts(r.created_at)}
            return out
