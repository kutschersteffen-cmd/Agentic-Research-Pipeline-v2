from __future__ import annotations

from pathlib import Path

import typer

from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db.session import require_dsn

voting_app = typer.Typer(help="Voting recommendations: proxy statements and governance facts for the demo.")


@voting_app.command("load-demo")
def load_demo_cmd(directory: Path = typer.Argument(..., help="Folder with documents.json, documents/ and facts.json, e.g. data/voting/proxy_2026/.")) -> None:
    """Load proxy statements and their governance facts (needs the N-PX meetings: `arp stewardship load-npx`); safe to re-run."""
    from arp.domains.stewardiq.vote_demo import load_demo
    from arp.domains.stewardiq.vote_store import BadFact

    try:
        counts = load_demo(directory, require_dsn(get_settings()))
    except (ClientInputError, BadFact, FileNotFoundError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    except KeyError as exc:
        typer.echo(f"A fact or document entry has no {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"documents {counts['documents']}, facts {counts['facts']} created")


@voting_app.command("load-provider")
def load_provider_cmd(file: Path = typer.Argument(..., help="CSV with provider,isin,meeting_date,proposal_text,recommendation.")) -> None:
    """Load a provider's recommendation file (licensed data, never committed); replaces the rows of the same file name."""
    from arp.domains.stewardiq.vote_provider import load_provider

    try:
        line = load_provider(file, require_dsn(get_settings()))
    except (ClientInputError, FileNotFoundError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(line)
