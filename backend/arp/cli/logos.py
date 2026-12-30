"""`arp db logos`: loads the logos of companies (spec company-logos)."""

from __future__ import annotations

from pathlib import Path

import typer

from arp.config import get_settings
from arp.db.session import require_dsn, transaction

logos_app = typer.Typer(help="Company logos.")


@logos_app.callback()
def _group() -> None:
    """Keeps `load` a command of its own: Typer folds a group of one command into it."""


@logos_app.command("load")
def load_logos(
    folder: Path = typer.Argument(help="A clone of the logo repository: logos.csv and the folder logos/."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print what would change, and change nothing."),
) -> None:
    """Makes the stored logos equal to FOLDER: new, changed, and removed when the folder no longer has the company."""
    from arp.domains.data_hub.public import logos

    try:
        rows = logos.read_folder(folder)
    except logos.BadFolder as fault:
        typer.echo(str(fault), err=True)
        raise typer.Exit(1) from None
    with transaction(require_dsn(get_settings())) as session:
        count = logos.load(session, rows, dry_run=dry_run)
    typer.echo(f"{'Dry run: ' if dry_run else ''}{count}")
