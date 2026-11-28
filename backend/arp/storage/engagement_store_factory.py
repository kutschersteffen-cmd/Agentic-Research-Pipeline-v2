"""Single choke point for building the engagement store (API, CLI and monthly run all call this).

Rule R3 (Postgres single system of record): local file-store fallback is retired; all callers receive
``PostgresEngagementStore`` backed by ``ARP_POSTGRES_DSN``.
"""

from __future__ import annotations

from arp.config import Settings
from arp.db.session import require_dsn
from arp.storage.postgres_engagement_store import PostgresEngagementStore


def build_engagement_store(settings: Settings) -> PostgresEngagementStore:
    mode = getattr(settings, "engagement_store", "postgres")
    if mode not in ("postgres", "file"):
        raise ValueError(f"Unsupported engagement_store {mode!r}; Postgres is required.")
    return PostgresEngagementStore(require_dsn(settings))
