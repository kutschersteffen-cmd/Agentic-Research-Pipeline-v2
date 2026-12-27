"""`arp green-bonds ...`: load bonds, reported figures and dated lists, and calculate a list."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from pydantic import ValidationError

from arp.cli._shared import _run_store, cli_principal
from arp.config import get_settings
from arp.db.session import transaction
from arp.discovery.site_finder import build_web_search_client
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.estimate import Method, estimate, estimate_lines
from arp.domains.argus.green_bonds.model import Rules
from arp.domains.argus.green_bonds.package import Package
from arp.domains.argus.green_bonds.reading import calculation_input
from arp.domains.argus.green_bonds.report_search import search_reports
from arp.domains.argus.projects.store import ProjectError

green_bonds_app = typer.Typer(help="Green Bonds: load bonds, figures and lists, and calculate a list.")


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


@green_bonds_app.command("import")
def import_cmd(file: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    """Loads a package (JSON: bonds, pools, figures, lists). Loading it twice changes nothing."""
    try:
        written = service.import_package(Package.model_validate_json(file.read_bytes()), cli_principal(get_settings()).user_id)
    except (ValidationError, ProjectError) as error:
        raise _fail(str(error)) from error
    typer.echo(", ".join(f"{count} {name}" for name, count in written.model_dump().items()) + " added")


@green_bonds_app.command("take-over")
def take_over_cmd(
    run_id: str,
    say: list[str] = typer.Option([], "--say", help="Your answer where the reports leave a question open, such as share=financed."),
) -> None:
    """Brings what a run read from green bond reports into the calculation."""
    if any("=" not in s for s in say):
        raise _fail("Write an answer as question=answer, such as share=financed.")
    try:
        written = service.take_over(run_id, _run_store(), cli_principal(get_settings()).user_id, dict(s.split("=", 1) for s in say))
    except ProjectError as error:
        raise _fail(str(error)) from error
    typer.echo(f"{written.pools} pools, {written.figures} figures added")


@green_bonds_app.command("calculate")
def calculate_cmd(
    portfolio_id: str, as_of_date: str,
    older_bonds: bool = typer.Option(False, "--older-bonds", help="Also count reports of older bonds of the same framework."),
) -> None:
    """Prints what the bonds of a list achieve."""
    try:
        result = service.impact(portfolio_id, as_of_date, Rules(count_older_bonds=older_bonds, goals=True, stages=True, at_most_all=True))
    except ProjectError as error:
        raise _fail(str(error)) from error
    for measure, total in result.totals.items():
        typer.echo(f"{measure:<16}{total.amount:>14,.2f}{total.per_million:>10.2f} per EUR 1 million  {total.bonds:>4} bonds  "
                   f"covered {total.covered_low:.1%} to {total.covered_high:.1%}")


@green_bonds_app.command("estimate")
def estimate_cmd(
    portfolio_id: str, as_of_date: str,
    method: str = typer.Option("{}", "--method", help='Settings that differ from the standard, as JSON, such as {"rebound": 0.1}.'),
) -> None:
    """Prints the conservative estimate of the avoided CO2 beside the reported total, step by step."""
    try:
        settings = Method.model_validate_json(method)
        with transaction() as session:
            data = calculation_input(session, portfolio_id, as_of_date)
    except (ValidationError, ProjectError) as error:
        raise _fail(str(error)) from error
    result = estimate(estimate_lines(data), data.volume_eur, settings)
    typer.echo(f"reported {result.reported:,.0f} t a year")
    for step, tonnes in result.taken_off.items():
        typer.echo(f"  {step:<14}{-tonnes:>12,.0f}")
    typer.echo(f"{settings.name}: {result.estimate:,.0f} t a year, {result.per_million:.1f} per EUR 1 million")


def _reports() -> Path:
    return get_settings().documents_dir / "green-bonds"


@green_bonds_app.command("reports")
def reports_cmd(folder: Path = typer.Argument(..., exists=True, file_okay=False)) -> None:
    """Copies the PDF reports of a folder into ARP. The name of a file must be the one the figures name as their document."""
    typer.echo(f"{service.store_reports(folder, _reports())} reports added")


@green_bonds_app.command("look-again")
def look_again_cmd(portfolio_id: str, as_of_date: str) -> None:
    """Searches the reports for every figure that does not fit the others, and takes over what the report says."""
    try:
        done = service.look_again(portfolio_id, as_of_date, _reports())
    except ProjectError as error:
        raise _fail(str(error)) from error
    typer.echo(f"{done.figures} figures looked at again, {done.settled} settled by the report, {done.without_report} without a stored report")


@green_bonds_app.command("find-reports")
def find_reports_cmd() -> None:
    """Searches the web for reports ARP does not have yet. Only the names of issuers leave ARP."""
    outcome = asyncio.run(search_reports(build_web_search_client(get_settings().discovery_user_agent)))
    typer.echo(f"{outcome.searched} issuers searched, {outcome.found} new finds" + (". Stopped: the search engine refuses more questions" if outcome.stopped else ""))
