"""Stewardship monitoring triggers, kept across monthly runs.

Backed by PostgreSQL (``stw_triggers``; zero ``.jsonl`` writes under Rule R3).
"""

from __future__ import annotations

from pathlib import Path

from arp.schemas.triggers import UnifiedTrigger
from arp.stewardship.stores.triggers_store import STATUSES, PostgresTriggerStore, trigger_id_for


def trigger_id(issuer_id: str, rule: str) -> str:
    return trigger_id_for(issuer_id, rule)


class TriggerStore:
    """Postgres-backed trigger store preserving the ``TriggerStore(root)`` facade."""

    def __init__(self, root: Path | None = None, *, dsn: str | None = None) -> None:
        self.root = root
        self._store = PostgresTriggerStore(dsn=dsn)

    def record_run(self, month: str, triggers: list[dict]) -> list[UnifiedTrigger]:
        return self._store.record_run(month, triggers)

    def record_standards(self, dossier_id: str, checked_at: str, triggers: list[dict]) -> None:
        self._store.record_standards(dossier_id, checked_at, triggers)

    def last_run_at(self, month: str) -> str | None:
        return self._store.last_run_at(month)

    def stored_trigger(self, tid: str) -> dict | None:
        """The trigger as the latest run or standards check that raised it recorded it."""
        return self._store.stored_trigger(tid)

    def companies(self) -> dict[str, str]:
        """trigger_id -> the company name the latest run or standards check that raised it recorded."""
        return self._store.companies()

    def list_triggers(self, status: str | None = None) -> list[UnifiedTrigger]:
        return self._store.list_triggers(status=status)

    def transition(self, trigger_id: str, status: str, decided_by: str, reason: str = "") -> UnifiedTrigger:
        return self._store.transition(trigger_id, status, decided_by, reason)


__all__ = ["STATUSES", "TriggerStore", "trigger_id"]
