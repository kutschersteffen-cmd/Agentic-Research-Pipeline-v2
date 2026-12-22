"""Single choke point for building the portfolio store (both the CLI and the API call this)."""

from __future__ import annotations

from arp.config import Settings
from arp.db.session import require_dsn
from arp.storage.issuer_sectors import IssuerSectorStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore


def build_portfolio_store(settings: Settings) -> PostgresPortfolioStore:
    return PostgresPortfolioStore(require_dsn(settings), IssuerSectorStore(settings.postgres_dsn))
