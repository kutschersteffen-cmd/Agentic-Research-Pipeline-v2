"""`arp drivers`: import drivers (with proposed links) from a folder of JSON files and list them (spec theme-drivers,
slice 1)."""

from __future__ import annotations

from pathlib import Path

import typer

from arp.cli._shared import _taxonomy_store
from arp.domains.rd_lab import public as rd_lab

drivers_app = typer.Typer(help="Regulatory, policy and technology drivers of themes.")


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


@drivers_app.command("import")
def import_drivers(
    folder: Path,
    by: str = typer.Option(..., "--by", help="Name recorded as creator of the drivers and proposer of their links."),
) -> None:
    """Read every *.json file of the folder as one driver, with an optional `links` list of proposed links."""
    if not folder.is_dir():
        raise _fail(f"no folder {folder}")
    result = rd_lab.import_drivers(_taxonomy_store(), folder, by)
    for line in result.lines:
        typer.echo(line)
    if result.failure:
        raise _fail(result.failure)


@drivers_app.command("list")
def list_drivers(kind: str | None = typer.Option(None, "--kind"), stage: str | None = typer.Option(None, "--stage")) -> None:
    """One line per driver: id, kind, jurisdiction, stage, approved/proposed links, title."""
    for d in rd_lab.list_drivers(kind, stage):
        typer.echo(f"{d.driver_id} {d.kind} {d.jurisdiction} {d.stage} {d.links_approved}/{d.links_proposed} {d.title}")
