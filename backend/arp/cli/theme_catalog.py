"""`arp theme-catalog`: the theme catalog commands (spec theme-catalog)."""

from __future__ import annotations

import typer

from arp.cli._shared import _taxonomy_store
from arp.domains.rd_lab import public as rd_lab

theme_catalog_app = typer.Typer(help="Collect, draft and review candidate themes.")


@theme_catalog_app.command("gaps")
def gaps() -> None:
    """List the EXIOBASE sectors that no taxonomy's latest version covers."""
    typer.echo("\n".join(rd_lab.sector_gaps(_taxonomy_store().list_all()).lines))
