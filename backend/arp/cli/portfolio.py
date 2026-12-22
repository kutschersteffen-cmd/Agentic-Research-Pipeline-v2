from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import typer

from arp.cli._shared import _portfolio_store
from arp.config import get_settings
from arp.portfolio.mock_data import generate_demo_dataset

portfolio_app = typer.Typer(help="Portfolio holdings aggregation, analytics, and NL Q&A.")


@portfolio_app.command("seed-demo")
def portfolio_seed_demo() -> None:
    """Seeds the built-in illustrative multi-portfolio demo dataset (see
    arp/portfolio/mock_data.py): companies, securities (incl. one
    deliberately unresolved instrument), 4 quarterly holdings snapshots
    across 4 portfolios, climate data-point observations with a validated
    internal-API/extraction cross-check, and ingested news items.
    Deterministic and safe to re-run.
    """
    store = _portfolio_store()
    summary = asyncio.run(generate_demo_dataset(store, today=date.today()))
    typer.echo(json.dumps(summary.__dict__, indent=2))



@portfolio_app.command("chart")
def portfolio_chart(
    chart_type: str = typer.Option("bar", "--type", help="bar | pareto | donut | trend"),
    group_by: str = typer.Option("issuer", "--group-by", help="issuer | sector | region"),
    metric: str = typer.Option("exposure_eur", "--metric",
                               help="exposure_eur | financed_emissions | waci | composite_risk | walk_talk_gap"),
    top: int = typer.Option(10, "--top", help="Rows to keep (at least 1)."),
    portfolio: str = typer.Option(None, "--portfolio", help="Only this portfolio's holdings."),
    asset_class: str = typer.Option(None, "--asset-class", help="equity | fixed_income"),
    sector: str = typer.Option(None, "--sector"),
    region: str = typer.Option(None, "--region"),
    hotspots_only: bool = typer.Option(False, "--hotspots-only"),
    export: str = typer.Option("json", "--export", help="json | svg | png"),
    output: Path = typer.Option(None, "--output", help="Write here instead of stdout (required for png)."),
) -> None:
    """The StewardIQ Portfolio Monitor's EUR charts as JSON, SVG or PNG (spec stewardiq-portfolio-monitor-design D8)."""
    from arp.db.session import require_dsn
    from arp.domains.stewardiq.portfolio_monitor.monitor import MonitorFilters, MonitorInputError, chart_from_db
    from arp.domains.stewardiq.portfolio_monitor.vega import RendererMissing, render_png, render_svg

    def fail(message: str) -> None:
        typer.echo(message, err=True)
        raise typer.Exit(2)

    if export not in ("json", "svg", "png"):
        fail("--export must be one of json, svg, png")
    if export == "png" and output is None:
        fail("--export png needs --output")
    filters = MonitorFilters(portfolio_id=portfolio, asset_class=asset_class, sector=sector, region=region,
                             hotspots_only=hotspots_only)
    try:
        spec = chart_from_db(require_dsn(get_settings()), filters, chart_type=chart_type, group_by=group_by,
                             metric=metric, top=top)
    except MonitorInputError as exc:
        msg = str(exc)
        fail(f"--portfolio: {msg}" if msg.startswith("unknown portfolio_id") else
             f"--{msg}".replace("_", "-", 1) if msg.startswith("asset_class") else msg)
    try:
        if export == "json":
            payload: str | bytes = spec.model_dump_json(indent=2)
        elif export == "svg":
            payload = render_svg(spec)
        else:
            payload = render_png(spec)
    except RendererMissing as exc:
        fail(str(exc))
    if output is not None:
        output.write_bytes(payload) if isinstance(payload, bytes) else output.write_text(payload, encoding="utf-8")
    else:
        typer.echo(payload)
