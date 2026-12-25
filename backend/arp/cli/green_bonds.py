"""`arp green-bonds ...`: load bonds, reported figures and dated lists, and calculate a list."""

from __future__ import annotations

from pathlib import Path

import typer
from pydantic import ValidationError

from arp.cli._shared import _run_store, cli_principal
from arp.config import get_settings
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.model import Rules
from arp.domains.argus.green_bonds.package import Package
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
        result = service.impact(portfolio_id, as_of_date, Rules(count_older_bonds=older_bonds))
    except ProjectError as error:
        raise _fail(str(error)) from error
    for measure, total in result.totals.items():
        typer.echo(f"{measure:<16}{total.amount:>14,.2f}{total.per_million:>10.2f} per EUR 1 million  {total.bonds:>4} bonds  "
                   f"covered {total.covered_low:.1%} to {total.covered_high:.1%}")
