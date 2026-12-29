"""`arp db graph`: loads and shows the company graph (spec company-graph)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import typer

from arp.config import get_settings
from arp.db.session import require_dsn, transaction

graph_app = typer.Typer(help="Company graph: subsidiaries, directors and officers.")

_GLEIF_PAUSE = 1.1  # GLEIF allows 60 requests a minute


def _company_ids(session, refs: list[str]) -> list:
    from arp.db.company_view import resolve_ref

    ids = {ref: resolve_ref(session, ref) for ref in refs}
    if unknown := [ref for ref, company_id in ids.items() if company_id is None]:
        typer.echo(f"unknown company {', '.join(unknown)}", err=True)
        raise typer.Exit(1)
    return list(ids.values())


async def _load(companies: list[tuple], fetch: Callable[[str], Awaitable]) -> None:
    """Fetches and stores one company after the other, so a stop keeps what is done."""
    from arp.domains.data_hub.public import company_graph

    dsn, stored, without, failed = require_dsn(get_settings()), 0, 0, 0
    for company_id, name, identifier in companies:
        try:
            found = await fetch(identifier)
            with transaction(dsn) as session:
                count = company_graph.store_entities(session, company_id, found)
            typer.echo(f"{name}: {count}")
            stored += count
        except company_graph.NoList as none:
            typer.echo(f"{name}: {none}")
            without += 1
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            typer.echo(f"{name}: failed: {exc!r:.200}")
            failed += 1
    typer.echo(f"{len(companies)} companies, {stored} subsidiaries, {without} without a list, {failed} failed")
    if failed:
        raise typer.Exit(1)


@graph_app.command("load-sec-subsidiaries")
def load_sec_subsidiaries(
    company: list[str] = typer.Option([], "--company", help="A company: a UUID or SCHEME:value. Repeatable; default every company with an SEC number."),
) -> None:
    """Reads the list of subsidiaries in each company's newest 10-K or 20-F. One SEC request a second."""
    from arp.db.models import IdScheme
    from arp.domains.data_hub.public import company_graph
    from arp.ingestion.edgar import EdgarDocumentSource

    settings = get_settings()
    with transaction(require_dsn(settings)) as session:
        companies = company_graph.companies_with(session, IdScheme.CIK, _company_ids(session, company))
    edgar = EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir, submissions_ttl_hours=settings.edgar_submissions_ttl_hours)
    asyncio.run(_load(companies, lambda cik: company_graph.from_annual_report(edgar, cik)))


@graph_app.command("load-gleif-subsidiaries")
def load_gleif_subsidiaries(
    company: list[str] = typer.Option([], "--company", help="A company: a UUID or SCHEME:value. Repeatable; default every company with an ISIN."),
) -> None:
    """Reads the entities GLEIF links to each company, found by its ISIN. At most 60 requests a minute."""
    from arp.db.models import IdScheme
    from arp.discovery.gleif import lei_for_isin
    from arp.domains.data_hub.public import company_graph

    with transaction(require_dsn(get_settings())) as session:
        companies = company_graph.companies_with(session, IdScheme.ISIN, _company_ids(session, company))

    async def pause(_request: httpx.Request) -> None:
        await asyncio.sleep(_GLEIF_PAUSE)

    async def run() -> None:
        async with httpx.AsyncClient(timeout=30.0, event_hooks={"request": [pause]}) as client:
            async def fetch(isin: str):
                if (lei := await lei_for_isin(client, isin)) is None:
                    raise company_graph.NoList("no LEI for its ISIN")
                return await company_graph.from_gleif(client, lei, datetime.now(UTC).date())

            await _load(companies, fetch)

    asyncio.run(run())


@graph_app.command("load-insiders")
def load_insiders(files: list[Path] = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    """Loads directors and officers from SEC's quarterly insider data sets (`2026q3_form345.zip`). Address and share deals are never read."""
    from arp.domains.data_hub.public import company_graph

    for path in files:
        with transaction(require_dsn(get_settings())) as session:
            issuers = company_graph.issuers_by_cik(session)
            found = company_graph.read_insider_zip(path, issuers.keys())
            people, roles = company_graph.store_roles(session, found.people, issuers)
            blocked = company_graph.blocked_numbers(session)
        firms = sorted({f.name for f in found.firms if f.sec_number not in blocked})
        typer.echo(f"{path.name}: {people} people, {roles} roles")
        if firms:
            typer.echo(f"left out as funds or firms ({len(firms)}): {'; '.join(firms)}")


@graph_app.command("forget-person")
def forget(sec_number: str) -> None:
    """Deletes a person with every role and keeps later loads from bringing them back. SEC_NUMBER: the person's CIK."""
    from arp.domains.data_hub.public import company_graph

    if not sec_number.isdigit() or len(sec_number) > 10:
        typer.echo("SEC_NUMBER has at most 10 digits", err=True)
        raise typer.Exit(2)
    with transaction(require_dsn(get_settings())) as session:
        found = company_graph.forget_person(session, sec_number)
    typer.echo("deleted and blocked" if found else "not stored; blocked for later loads")
    typer.echo("Not reached: answers Ask ARP saved, the reads and audit trails behind them, exported files and backups. They may still hold the name.")
