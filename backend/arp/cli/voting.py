from __future__ import annotations

from pathlib import Path

import typer

from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db.session import require_dsn
from arp.domains.stewardiq.vote_dossier_schema import build_ballot_schema

voting_app = typer.Typer(help="Voting recommendations: proxy statements and governance facts for the demo.")


@voting_app.command("load-demo")
def load_demo_cmd(directory: Path = typer.Argument(..., help="Folder with documents.json, documents/ and facts.json (and optionally committees.json and figures.json), e.g. data/voting/proxy_2026/.")) -> None:
    """Load proxy statements and their governance facts (needs the meetings: our own votes from `scripts/ingest_vds.py`, else the index fund's from `arp stewardship load-npx`); safe to re-run."""
    from arp.domains.stewardiq.vote_demo import load_demo
    from arp.domains.stewardiq.vote_store import BadFact

    extras: dict[str, int] = {}
    try:
        counts = load_demo(directory, require_dsn(get_settings()), extras)
    except (ClientInputError, BadFact, FileNotFoundError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    except KeyError as exc:
        typer.echo(f"A fact or document entry has no {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"documents {counts['documents']}, facts {counts['facts']} created")
    if any(extras.values()):
        typer.echo(f"committees of {extras['committees']} meetings, figures of {extras['figures']} meetings stored")
    from arp.domains.stewardiq import vote_builder

    try:
        added = vote_builder.add_examples(require_dsn(get_settings()), "load-demo")
        typer.echo(f"Example policies added: {', '.join(added) if added else 'none (they exist)'}")
    except vote_builder.NoRules:
        typer.echo("Example policies skipped: the active guidelines have no rules")


@voting_app.command("facts")
def facts_cmd(
    meeting: str = typer.Option(..., "--meeting", help="Meeting id (`vote_meetings.meeting_id`)."),
    document: str = typer.Option(..., "--document", help="Id of a stored proxy statement (`vote_documents.document_id`)."),
) -> None:
    """Read the governance facts of a stored proxy statement with the extraction pipeline (needs a model) and keep them for the meeting."""
    import asyncio

    from arp.domains.stewardiq import vote_facts
    from arp.domains.stewardiq.vote_store import BadFact, NotFound
    from arp.domains.stewardiq.vote_workflow import VoteRefused

    settings = get_settings()
    try:
        counts = asyncio.run(vote_facts.read_and_store(require_dsn(settings), settings, meeting, document, "cli"))
    except (NotFound, BadFact, VoteRefused) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"facts {counts['facts_stored']} stored, {counts['grounded']} grounded")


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


@voting_app.command("analysis-golden")
def analysis_golden_cmd(
    cases: Path = typer.Option(..., "--cases", help="JSON file with the cases: id, item, question, document, expected (yes, no or not_found)."),
    min_correct: float = typer.Option(0.9, "--min-correct", min=0.0, max=1.0, help="Share of cases that must be answered correctly."),
) -> None:
    """Answer the golden questions with the model (needs a model) and exit 1 when fewer than `--min-correct` are correct."""
    import asyncio
    import json

    from arp.domains.stewardiq import vote_analysis
    from arp.llm.factory import build_llm_client

    try:
        data = json.loads(cases.read_text(encoding="utf-8"))["cases"]
    except (OSError, ValueError, KeyError) as exc:
        typer.echo(f"Cannot read the cases: {exc}", err=True)
        raise typer.Exit(1) from exc
    if not data:
        typer.echo("The file has no cases", err=True)
        raise typer.Exit(1)
    # The golden set needs no database: it checks the text of the schema the code ships.
    results = asyncio.run(vote_analysis.golden(build_llm_client(get_settings()), data, build_ballot_schema()))
    for r in results:
        typer.echo(f"{r['id']}: expected {r['expected']}, got {r['got']}{'' if r['correct'] else '  <- wrong'}")
    share = sum(r["correct"] for r in results) / len(results)
    typer.echo(f"{share:.0%} correct (needs {min_correct:.0%})")
    if share < min_correct:
        raise typer.Exit(1)
