"""`arp theme-tracking`: measure the tracked catalog themes on a week's signal texts and list the trends (spec
theme-tracking, slices 1 and 3)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from arp.cli._shared import _taxonomy_store
from arp.config import get_settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.emerging_themes.pipeline import current_period
from arp.emerging_themes.signal_store import SignalStore
from arp.llm.factory import build_llm_client
from arp.universe import UniverseRejected, load_company_universe

theme_tracking_app = typer.Typer(help="How the tracked catalog themes develop in the week's news and filings.")


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


@theme_tracking_app.command("run")
def run(
    period: str | None = typer.Option(None, "--period", help="ISO week such as 2026-W49; the current week by default."),
    universe: Path | None = typer.Option(None, "--universe", help="Universe file (CSV or JSON): also find which of its companies the texts name."),
) -> None:
    """Track every tracked theme on the week's texts; a second run of a week replaces the first."""
    settings = get_settings()
    dsn = require_dsn(settings)
    try:
        companies = load_company_universe(universe) if universe else []
    except (UniverseRejected, OSError) as e:
        raise _fail(str(e)) from e
    try:
        document = asyncio.run(rd_lab.track_week(
            dsn, _taxonomy_store(), SignalStore(dsn), period or current_period(), companies, _role_llm(settings, companies),
            settings.theme_tracking_max_role_calls,
        ))
    except rd_lab.TrackingError as e:
        raise _fail(str(e)) from e
    typer.echo(rd_lab.run_line(document))


def _role_llm(settings, companies):
    """The model that names company roles; None (no roles, said on stderr) when there are no companies, no role calls or no model."""
    if not companies or settings.theme_tracking_max_role_calls <= 0:
        return None
    try:
        return build_llm_client(settings)
    except Exception as e:  # noqa: BLE001 - tracking without roles beats no tracking
        typer.echo(f"no company roles: {e}", err=True)
        return None


@theme_tracking_app.command("list")
def list_trends() -> None:
    """One line per tracked theme with its trend flag and latest share."""
    dsn = require_dsn(get_settings())
    try:
        lines = rd_lab.tracking_lines(rd_lab.load_records(dsn), rd_lab.load_documents(dsn))
    except rd_lab.TrackingError as e:
        raise _fail(str(e)) from e
    typer.echo("\n".join(lines))


@theme_tracking_app.command("terms")
def terms() -> None:
    """The extra queries the radar's EDGAR and GDELT sources take from the tracked definitions and drivers, one line each."""
    theme_groups, driver_groups = rd_lab.query_plan(get_settings())
    lines = [*(" OR ".join(g) for g in theme_groups), *(f"driver {d}: {' OR '.join(g)}" for d, g in driver_groups)]
    groups = [*theme_groups, *(g for _, g in driver_groups)]
    typer.echo("\n".join([*lines, f"queries: {len(groups)}, terms: {sum(map(len, groups))}"]))
