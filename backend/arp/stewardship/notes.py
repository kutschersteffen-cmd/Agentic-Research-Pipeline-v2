"""Notes on a company (spec ``stewardship-priority-worklist``): comments and remarks, kept across quarters, add-only.

Backed by PostgreSQL (``stw_notes``; zero ``.jsonl`` writes under Rule R3).
"""

from __future__ import annotations

from pathlib import Path

from arp.stewardship.stores.notes_store import MAX, PREVIEW, PostgresNoteStore


class NoteLog:
    """Postgres-backed note log preserving the ``NoteLog(root)`` facade."""

    def __init__(self, root: Path | None = None, *, dsn: str | None = None) -> None:
        self.root = root
        self._store = PostgresNoteStore(dsn=dsn)

    def add(self, company_id: str, text: str, by: str, scope: str) -> dict:
        return self._store.add(company_id, text, by, scope)

    def notes(self, company_id: str) -> list[dict]:
        """The company's notes, last appended first."""
        return self._store.notes(company_id)

    def summary(self) -> dict[str, dict]:
        """company_id -> {"count", "latest": {"text" (first 120 characters), "by", "at"}} for companies with notes."""
        return self._store.summary()


__all__ = ["MAX", "PREVIEW", "NoteLog"]
