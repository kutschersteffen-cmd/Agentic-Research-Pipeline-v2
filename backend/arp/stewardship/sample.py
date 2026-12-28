"""Merges the house universe with live vote ledger and Risk Monitoring alert fields."""

from __future__ import annotations

from pathlib import Path

from arp.config import get_settings
from arp.db.session import require_dsn
from arp.db.table_versions import kept
from arp.stewardship import alerts_feed, vote_ledger_feed
from arp.stewardship.house import house_build
from arp.stewardship.universe import HouseBuild


def vote_items(runs_dir: Path | None = None, house_issuers: list[dict] | None = None, held: dict | None = None) -> list[dict]:
    """Every decision from the vote ledger (`vote_ledger_feed`)."""
    settings = get_settings()
    dsn = require_dsn(settings)
    return vote_ledger_feed.ledger_rows(dsn, settings.vote_monitoring_window_days, house_issuers, held)


@kept
def _house_vote_fields(_dsn: str) -> dict[str, dict]:
    """The vote fields of every house issuer: 60,000 decisions counted once, until a vote, a holding or a setting changes."""
    build = house_build()
    return vote_ledger_feed.issuer_fields(vote_items(house_issuers=build.universe["issuers"], held=build.held))


def portfolio_alerts() -> list:
    """Every Risk Monitoring alert, current status folded in."""
    from arp.storage.alert_queries import list_alerts
    from arp.storage.portfolio_store_factory import build_portfolio_store

    return list_alerts(build_portfolio_store(get_settings()))


def load_sample(
    _unused: Path | None = None,
    votes: list[dict] | None = None,
    alerts: list | None = None,
    base: dict | None = None,
    build: HouseBuild | None = None,
) -> dict:
    """The house issuers (`house_universe()`, or `base`) with live vote ledger and alert fields merged in."""
    sample = base if base is not None else (build or house_build()).universe
    if votes is not None or base is not None:
        vote_fields = vote_ledger_feed.issuer_fields(vote_items(house_issuers=sample["issuers"]) if votes is None else votes)
    else:
        vote_fields = _house_vote_fields(require_dsn(get_settings()))
    merged = [
        vote_fields,
        alerts_feed.issuer_fields(portfolio_alerts() if alerts is None else alerts),
    ]
    for fields in merged:
        for issuer in sample["issuers"]:
            issuer["fields"].update(fields.get(issuer["issuer_id"], {}))
    return sample
