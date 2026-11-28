"""Engagement programmes (spec ``stewardship-priority-worklist`` + StewardIQ F06): standing, named company lists
such as "Climate engagement programme", stored in PostgreSQL (``stw_programmes`` and
``stw_programme_lifecycle_events``).

Zero ``.jsonl`` writes (Rule R3). All 6 built-in programmes (``climate``, ``nature``, ``governance``, ``ai``,
``supply_chain``, ``norm_violations``) are seeded idempotently; custom programmes are row-extensible.
"""

from __future__ import annotations

from pathlib import Path

from arp.schemas.engagement import EngagementRecord
from arp.stewardship.stores._common import BUILTIN_DISPLAY_NAMES, BUILTIN_FIR_THEMES
from arp.stewardship.stores.programmes_store import (
    PostgresProgrammeStore,
    UnknownProgramme,
    programme_id_from_name,
)

BUILT_IN: dict[str, str] = dict(BUILTIN_DISPLAY_NAMES)
THEMES: dict[str, str] = dict(BUILTIN_FIR_THEMES)


def programme_id(name: str) -> str:
    return programme_id_from_name(name)


class ProgrammeLog:
    """Postgres-backed programme log preserving the ``ProgrammeLog(root)`` facade."""

    def __init__(self, root: Path | None = None, *, dsn: str | None = None) -> None:
        self.root = root
        self._store = PostgresProgrammeStore(dsn=dsn)

    def _fold(self) -> tuple[dict[str, dict], dict[str, dict[str, dict]]]:
        return self._store.fold()

    def programmes(self) -> list[dict]:
        return self._store.programmes()

    def programme(self, pid: str) -> dict:
        return self._store.programme(pid)

    def memberships(self) -> dict[str, list[dict]]:
        """issuer id -> its proposed and confirmed programmes, in programme order (for worklist rows)."""
        return self._store.memberships()

    def create(self, name: str, by: str) -> dict:
        return self._store.create(name, by)

    def change(
        self,
        pid: str,
        names: dict[str, str],
        add: list[str],
        remove: list[str],
        end: list[str],
        reason: str | None,
        by: str,
    ) -> None:
        """Proposes ``add`` (house-universe companies), drops proposed ``remove``, ends confirmed ``end`` with a reason."""
        self._store.change(pid, names, add, remove, end, reason, by)

    def confirm(self, pid: str, by: str) -> int:
        return self._store.confirm(pid, by)

    def suggestions(self, pid: str, names: dict[str, str], records: list[EngagementRecord]) -> list[dict]:
        """House-universe companies with an open or stalled issue whose theme maps to the programme."""
        return self._store.suggestions(pid, names, records)


__all__ = ["BUILT_IN", "THEMES", "ProgrammeLog", "UnknownProgramme", "programme_id"]
