from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from pathlib import Path

import typer

from arp.checks.effectiveness import effectiveness
from arp.cli._shared import _and_drain, _exit_if_failed, _run_store
from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db.fields import SchemaRegistry
from arp.db.semantic_seed import build_capex_schema
from arp.domains.transition.public import RULEBOOK_SCHEMA_ID, mirror_from_data_dir
from arp.extraction.pipeline import create_extraction_run
from arp.extraction.schema_builder import draft_schema
from arp.job_runtime.jobs import RunBusy, enqueue_new_run, enqueue_run
from arp.llm.factory import batch_settings, build_llm_client, build_verifier_llm_client
from arp.orchestration.resume import NotResumable, check_resumable
from arp.presets.registry import PRESETS, install_preset
from arp.review.analytics import MONTH_PATTERN, monthly_totals
from arp.runtime.extraction_kinds import EXTRACTION_KINDS, kinds_overview
from arp.schemas.common import JobStatus
from arp.schemas.datapoints import DataPointSchema
from arp.transition_data.rule_book import RuleBookNotFound
from arp.universe import load_company_universe

extract_app = typer.Typer(help="Schema-driven data-point extraction.")


@extract_app.command("draft-schema")
def extract_draft_schema(criteria_text: str, out: Path = typer.Option(...)) -> None:
    settings = get_settings()
    llm = build_llm_client(settings)
    schema, _usage = asyncio.run(draft_schema(criteria_text, llm))
    out.write_text(schema.model_dump_json(indent=2))
    typer.echo(f"Wrote schema with {len(schema.fields)} fields to {out}")



presets_app = typer.Typer(help="Built-in schema presets.")
extract_app.add_typer(presets_app, name="presets")


@presets_app.command("list")
def presets_list() -> None:
    for pid, build in PRESETS.items():
        schema = build()
        typer.echo(f"{pid}\t{schema.name}\t{len(schema.fields)} fields")


@presets_app.command("install")
def presets_install(preset_id: str) -> None:
    try:
        saved = install_preset(preset_id, SchemaRegistry())
    except KeyError:
        typer.echo(f"Unknown preset '{preset_id}'.", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Installed {saved.schema_id} v{saved.version}")


@presets_app.command("install-builtins")
def presets_install_builtins() -> None:
    """Release every bundled preset and the rule-book mirror in the register; stops at the first error."""
    registry = SchemaRegistry()
    try:
        for built in _builtin_schemas(registry):
            schema, released = registry.release_builtin(built, released_by="system:builtin")
            typer.echo(f"{schema.schema_id} v{schema.version} {'released' if released else 'unchanged'}")
    except (ClientInputError, RuleBookNotFound) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc


@extract_app.command("kinds")
def extract_kinds() -> None:
    """Every kind of extraction, the schema it reads and how much of the template that schema has filled."""
    typer.echo("KIND  SCHEMA  VERSION  FIELDS  OPEN")
    for row in kinds_overview(SchemaRegistry()):
        typer.echo("  ".join("-" if row[key] is None else str(row[key]) for key in ("kind", "schema_id", "version", "fields", "open_entries")))


def _builtin_schemas(registry: SchemaRegistry) -> Iterator[DataPointSchema]:
    yield from (build() for build in PRESETS.values())
    try:
        released = registry.latest_released(RULEBOOK_SCHEMA_ID)
    except KeyError:
        released = None
    yield mirror_from_data_dir(released)
    yield from (kind.build() for kind in EXTRACTION_KINDS if kind.build is not None and kind.schema_id not in PRESETS)
    yield build_capex_schema()  # the seeded schema of the capex metric: not a kind of extraction, but its keys are filled too


@extract_app.command("run")
def extract_run(
    schema_file: Path = typer.Option(None, "--schema"),
    universe: Path = typer.Option(None),
    trial: bool = typer.Option(False, "--trial", help="Allow draft fields; the run is marked as a trial."),
    run_id: str = typer.Option(None, "--run-id", help="Resume this run (any batch run type) instead of starting one."),
    batch: bool = typer.Option(False, "--batch", help="Use the Message Batches API: 50% cheaper, slower."),
    use_current_settings: bool = typer.Option(
        False, "--use-current-settings", help="With --run-id: resume a run that did not store its settings with today's settings."),
) -> None:
    if use_current_settings and not run_id:
        typer.echo("--use-current-settings needs --run-id.", err=True)
        raise typer.Exit(1)
    settings = batch_settings(get_settings(), batch)
    if run_id:
        run_store = _run_store()

        async def resume_as_job() -> None:  # the job runs here, in this process: `_and_drain` runs what was enqueued
            check_resumable(run_store, run_id, use_current_settings=use_current_settings)
            enqueue_run(run_store, run_id, settings, mode="resume", use_current_settings=use_current_settings)

        try:
            asyncio.run(_and_drain(resume_as_job(), own_run=run_id))
        except (NotResumable, RunBusy) as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from exc
        if (finished := run_store.load_manifest(run_id)).status == JobStatus.FAILED:
            typer.echo(finished.error or "The run failed.", err=True)
            raise typer.Exit(1)
        typer.echo(f"Run complete: {run_id} (see runs/{run_id}/)")
        return
    if schema_file is None or universe is None:
        typer.echo("Pass --schema and --universe, or --run-id to resume a run.", err=True)
        raise typer.Exit(1)
    build_llm_client(settings)  # a missing key fails here, before a run exists (the job builds its own clients)
    build_verifier_llm_client(settings)
    schema = DataPointSchema.model_validate_json(schema_file.read_text())
    companies = load_company_universe(universe)
    typer.echo(f"Extracting schema '{schema.name}' ({len(schema.fields)} fields) across {len(companies)} companies...")
    run_store = _run_store()

    async def start() -> str:  # the job runs here, in this process: `_and_drain` runs what was enqueued
        run_id = create_extraction_run(schema, companies, settings, run_store, trial=trial)  # stores the step settings `arp xbrl verify` reads
        enqueue_new_run(run_store, run_id, settings)
        return run_id

    run_id = asyncio.run(_and_drain(start()))
    _exit_if_failed(run_store, run_id)
    typer.echo(f"Run complete: {run_id} (see runs/{run_id}/)")


@extract_app.command("check-effectiveness")
def extract_check_effectiveness() -> None:
    """Per check and field version: how often a firing check led a reviewer to correct or reject the value."""
    stats = effectiveness(_run_store())
    typer.echo(f"{'check':<28}{'field':<28}{'ver':>4}{'fired':>7}{'decided':>9}{'hit%':>7}{'overturn%':>11}")
    for s in stats:
        typer.echo(
            f"{s.check_id:<28}{s.field_id:<28}{s.field_version if s.field_version is not None else '-':>4}"
            f"{s.fired:>7}{s.decided:>9}{s.hit_rate:>7.0%}{s.overturn_rate:>11.0%}"
        )


@extract_app.command("review-analytics")
def extract_review_analytics(month: str = typer.Option(..., help="YYYY-MM")) -> None:
    """Reviewer correction reasons in a month, by field, extractor model and document type."""
    if not re.match(MONTH_PATTERN, month):
        raise typer.BadParameter("expected YYYY-MM", param_hint="--month")
    typer.echo(f"{'field':<28}{'model':<26}{'doc type':<22}{'reason':<24}{'count':>6}")
    for t in monthly_totals(_run_store(), month):
        typer.echo(f"{t.field_id:<28}{t.model or '-':<26}{t.doc_type or '-':<22}{t.reason:<24}{t.count:>6}")
