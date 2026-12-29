"""What the registers answered, kept in Postgres (`app_documents`, namespace `filing_registers`) so that one search of many
companies does not ask a register for the same thing twice. Under stand-ins an entry counts only while `registers.json` is
unchanged: its hash is part of the key."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn

NAMESPACE = "filing_registers"


class Kept:
    def __init__(self, settings: Settings) -> None:
        self._repo = JsonDocumentRepo(require_dsn(settings), NAMESPACE)
        self._scope = "live"
        if settings.standins_dir:
            path = settings.standins_dir / "registers.json"
            self._scope = "standin-" + hashlib.sha256(path.read_bytes() if path.exists() else b"").hexdigest()[:16]

    def get(self, key: str, max_age: timedelta | None = None):
        """The data kept under `key`, or None when there is none or it is older than `max_age`."""
        entry = self._repo.get(f"{self._scope}:{key}")
        if entry is None or (max_age and datetime.fromisoformat(entry["saved"]) < datetime.now(UTC) - max_age):
            return None
        return entry["data"]

    def put(self, key: str, data) -> None:
        self._repo.put(f"{self._scope}:{key}", {"saved": datetime.now(UTC).isoformat(), "data": data})
