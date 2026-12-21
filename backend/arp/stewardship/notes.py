"""Notes on a company (spec `stewardship-priority-worklist`): comments and remarks, kept across quarters, add-only.

The log is `stewardship_notes` in `app_log_rows`; no route edits or deletes a note, and notes change no score.
"""

from __future__ import annotations

from datetime import UTC, datetime

from arp.db.log_rows import LogRows
from arp.schemas.common import new_id

MAX = 2000
PREVIEW = 120


class NoteLog:
    def __init__(self, dsn: str) -> None:
        self._log = LogRows(dsn, "stewardship_notes")

    def _all_notes(self) -> list[dict]:
        return self._log.rows()

    def add(self, company_id: str, text: str, by: str, scope: str) -> dict:
        text = text.strip()
        if not 1 <= len(text) <= MAX:
            raise ValueError("A note needs 1 to 2,000 characters")
        note = {"note_id": new_id("note"), "company_id": company_id, "text": text, "by": by, "at": datetime.now(UTC).isoformat(), "scope": scope}
        self._log.append(note)
        return note

    def notes(self, company_id: str) -> list[dict]:
        """The company's notes, last appended first."""
        return [n for n in reversed(self._all_notes()) if n["company_id"] == company_id]

    def summary(self) -> dict[str, dict]:
        """company_id -> {"count", "latest": {"text" (first 120 characters), "by", "at"}} for companies with notes."""
        out: dict[str, dict] = {}
        for n in self._all_notes():
            s = out.setdefault(n["company_id"], {"count": 0})
            s["count"] += 1
            s["latest"] = {"text": n["text"][:PREVIEW], "by": n["by"], "at": n["at"]}
        return out
