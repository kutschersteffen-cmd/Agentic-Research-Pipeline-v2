"""`arp involvement ...`: the demo company and the golden set of the controversial activities."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.session import require_dsn
from arp.domains.argus.involvement import golden
from arp.domains.argus.involvement.demo import seed_demo
from arp.domains.argus.involvement.rules import standard_rules
from arp.llm.factory import build_llm_client
from arp.retrieval.content_store_factory import content_store_for
from arp.runtime.extraction_kinds import schema_for

involvement_app = typer.Typer(help="Controversial activities: what a company does not do, with the evidence behind it.")


@involvement_app.command("seed-demo")
def seed_demo_cmd() -> None:
    """Stores one fictional company with evidence, or puts it and the rules back to the start. No model call."""
    settings = get_settings()
    typer.echo(seed_demo(require_dsn(settings), content_store_for(settings)))


@involvement_app.command("golden")
def golden_cmd(cases: Path = typer.Option(..., exists=True, dir_okay=False, help="Labelled cases (JSON Lines).")) -> None:
    """Reads the labelled cases with the real model, which costs money; exit 1 when the verdicts are not good enough."""
    lines, passed = asyncio.run(golden.score(golden.load_cases(cases), standard_rules(), build_llm_client(get_settings()), schema_for("involvement_activities", SchemaRegistry())))
    for line in lines:
        typer.echo(line)
    if not passed:
        raise typer.Exit(1)
