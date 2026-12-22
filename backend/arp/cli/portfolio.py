from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import typer

from arp.cli._shared import _portfolio_store
from arp.config import REPO_ROOT, get_settings
from arp.llm.factory import build_llm_client
from arp.portfolio.constituent_import import NOTIONAL_EUR, import_holdings_files
from arp.portfolio.mock_data import generate_demo_dataset
from arp.portfolio.monthly_run import run_month
from arp.portfolio.news.classifier import classify_article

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



@portfolio_app.command("import-constituents")
def portfolio_import_constituents(
    files: list[Path] = typer.Argument(..., help="Holdings .xlsx files; a path not found here is looked up from the repo root."),
    notional_eur: float = typer.Option(NOTIONAL_EUR, help="Assumed fund size in EUR; the files carry weights only."),
    fund_isin: str = typer.Option(None, "--fund-isin", help="The fund's ISIN, for one file not named Constituent_<ISIN>.xlsx."),
    project: str = typer.Option(None, "--project", help="Namespace portfolio ids and tag them project:<id>."),
) -> None:
    """Imports ETF holdings files as one portfolio per file, sizing each weight at the assumed notional.
    Constituent_<ISIN>.xlsx becomes portfolio_<isin>, any other name portfolio_<file stem>.
    Idempotent: a re-run overwrites the same snapshot."""
    paths = [f if f.is_absolute() or f.exists() else REPO_ROOT / f for f in files]
    try:
        summary = import_holdings_files(_portfolio_store(), paths, notional_eur, fund_isin, project)
    except (ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(json.dumps(summary, indent=2, ensure_ascii=False))


@portfolio_app.command("import-files")
def portfolio_import_files() -> None:
    """Imports the old portfolio files (groups, alert rules, holders, event logs, holdings revisions) from
    ARP_PORTFOLIOS_DIR into Postgres where no record exists yet. Runs once per database; the files stay."""
    counts = _portfolio_store().import_files()
    if counts is None:
        typer.echo("Already imported.")
        return
    for kind, n in counts.items():
        typer.echo(f"  {kind}: {n} imported")


@portfolio_app.command("classify-news")
def portfolio_classify_news() -> None:
    """Runs the LLM risk classifier over ingested, not-yet-classified news
    items and persists any resulting grounded risk flags. Requires
    ARP_ANTHROPIC_API_KEY."""
    llm = build_llm_client(get_settings())
    store = _portfolio_store()
    already_classified = {f.news_id for f in store.list_flags()}
    pending = [item for item in store.list_news() if item.news_id not in already_classified]

    async def _run() -> int:
        created = 0
        for item in pending:
            flag, _usage = await classify_article(item, llm)
            if flag is not None:
                store.append_flag(flag)
                created += 1
        return created

    created = asyncio.run(_run())
    typer.echo(f"Classified {len(pending)} article(s), created {created} risk flag(s).")



@portfolio_app.command("monthly-run")
def portfolio_monthly_run(
    month: str = typer.Option(..., help="YYYY-MM"),
    portfolio: list[str] = typer.Option(None, "--portfolio", help="Restrict to these portfolio_ids; repeatable. Default: all."),
    esg_provider: str = typer.Option(None, help="Default: `default`, or `simulated` for a month with only a simulated ESG load."),
) -> None:
    """Runs the monthly monitoring: alerts, then stewardship triggers. Blocked unless the month's loads are ok."""
    store = _portfolio_store()
    try:
        result = run_month(
            store, get_settings(), month, portfolio_ids=portfolio or [p.portfolio_id for p in store.list_portfolios()], esg_provider=esg_provider
        )
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(result.model_dump_json(indent=2))
    if result.status == "blocked":
        raise typer.Exit(1)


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
