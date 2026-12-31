from __future__ import annotations

import os

import typer

from arp.api.auth import Principal, load_users
from arp.config import Settings, get_settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.esef import EsefDocumentSource
from arp.ingestion.local_files import LocalFileDocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.ingestion.xbrl import XbrlFactSource
from arp.platform.storage.indexing_config import IndexingConfig
from arp.retrieval.content_store_factory import content_store_for
from arp.schemas.taxonomy import TaxonomyRef
from arp.storage.document_store import DocumentContentStore
from arp.storage.portfolio_store_factory import build_portfolio_store
from arp.storage.postgres_portfolio_store import portfolio_directories
from arp.storage.reporting_store import ReportingStore
from arp.storage.taxonomy_store import TaxonomyStore


def load_settings_or_exit() -> Settings:
    """The settings, or one plain line per error on stderr and exit 1."""
    from pydantic import ValidationError

    try:
        return get_settings()
    except ValidationError as exc:
        for error in exc.errors():
            where = f"{'.'.join(map(str, error['loc']))}: " if error["loc"] else ""
            typer.echo(where + error["msg"].removeprefix("Value error, "), err=True)
        raise typer.Exit(1) from exc


def require_database(settings: Settings, *, cutover: bool = True) -> str:
    """Postgres is set, reachable and (unless `cutover` is False) cut over, else the reason on stderr and exit 1.
    What the root callback checks for every command; `arp ontology` runs it itself, for `check` only."""
    from arp.db.session import require_cutover, require_postgres

    try:
        dsn = require_postgres(settings)
        if cutover:
            require_cutover(settings)
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    return dsn


async def _and_drain(coro, own_run: str | None = None):
    """Awaits `coro`, then runs every job it enqueued (event-driven refresh runs), and the jobs those enqueue, so the
    command needs no worker; prints the runs of those jobs except `own_run`, the one the command itself started."""
    from arp.job_runtime.jobs import collect_jobs, job_runs, run_until_done

    settings = get_settings()
    with collect_jobs() as enqueued:
        result = await coro
        ran: list[int] = []
        while pending := [job_id for job_id in enqueued if job_id not in ran]:
            ran += pending
            await run_until_done(settings, pending)
    own_run = own_run or (result if isinstance(result, str) else None)  # a command that starts a run returns its id
    started = [run_id for run_id in job_runs(require_dsn(settings), ran).values() if run_id and run_id != own_run] if ran else []
    if started:
        typer.echo(f"Refresh runs started: {', '.join(started)}")
    return result


def _exit_if_failed(run_store: RunStore, run_id: str) -> None:
    """A run started as a job does not raise its failure into the command: say it and exit 1."""
    from arp.schemas.common import JobStatus

    if (manifest := run_store.load_manifest(run_id)).status == JobStatus.FAILED:
        typer.echo(manifest.error or "The run failed.", err=True)
        raise typer.Exit(1)


def _reporting_store() -> ReportingStore:
    settings = get_settings()
    return ReportingStore(settings.reports_dir, settings.report_templates_dir, settings.report_images_dir)



def _document_content_store() -> DocumentContentStore:
    settings = get_settings()
    return content_store_for(settings)



def _registry() -> DocumentSourceRegistry:
    settings = get_settings()
    indexing_config = IndexingConfig.from_settings(settings)
    return DocumentSourceRegistry(
        [
            LocalFileDocumentSource(
                settings.documents_dir,
                content_store=_document_content_store(),
                max_concurrent_parses=settings.max_concurrent_parses,
                indexing_config=indexing_config,
            ),
            EdgarDocumentSource(
                settings.edgar_user_agent,
                settings.cache_dir,
                content_store=_document_content_store(),
                submissions_ttl_hours=settings.edgar_submissions_ttl_hours,
                indexing_config=indexing_config,
            ),
            *([EsefDocumentSource(settings.esef_index_url, settings.cache_dir, content_store=_document_content_store(),
                                  indexing_config=indexing_config)] if settings.esef_enabled else []),
        ],
        settings=settings,
    )



def _local_registry() -> DocumentSourceRegistry:
    """Local files only: for commands that must make no network request (`arp documents ingest-local`)."""
    settings = get_settings()
    return DocumentSourceRegistry(
        [LocalFileDocumentSource(
            settings.documents_dir, content_store=_document_content_store(),
            max_concurrent_parses=settings.max_concurrent_parses, indexing_config=IndexingConfig.from_settings(settings))],
        settings=settings,
    )


def _edgar_source() -> EdgarDocumentSource:
    settings = get_settings()
    return EdgarDocumentSource(
        settings.edgar_user_agent, settings.cache_dir, content_store=_document_content_store(),
        submissions_ttl_hours=settings.edgar_submissions_ttl_hours,
        indexing_config=IndexingConfig.from_settings(settings),  # the blob store tagged values are frozen into
    )


def _xbrl_source() -> XbrlFactSource:
    settings = get_settings()
    return XbrlFactSource(_edgar_source(), settings.cache_dir)



def _run_store() -> RunStore:
    settings = get_settings()
    return RunStore(require_dsn(settings), settings.runs_dir)



def _taxonomy_store() -> TaxonomyStore:
    settings = get_settings()
    return TaxonomyStore(settings.postgres_dsn)


def _parse_taxonomy_ref(ref: str) -> TaxonomyRef:
    """Parses 'tax_xxx' or 'tax_xxx:3' (id, or id:version)."""
    if ":" in ref:
        taxonomy_id, version_str = ref.rsplit(":", 1)
        return TaxonomyRef(taxonomy_id=taxonomy_id, version=int(version_str))
    return TaxonomyRef(taxonomy_id=ref, version=None)


def _resolve_taxonomy_ref_or_exit(ref_str: str):
    store = _taxonomy_store()
    ref = _parse_taxonomy_ref(ref_str)
    try:
        taxonomy = store.get(ref.taxonomy_id, ref.version)
    except ValueError as exc:  # e.g. an unmigrated core_isic_codes version
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    if taxonomy is None:
        typer.echo(f"Taxonomy not found: {ref_str}", err=True)
        raise typer.Exit(1)
    return taxonomy



def _portfolio_store():
    return build_portfolio_store(get_settings())


_portfolio_directories = portfolio_directories


def cli_principal(settings: Settings) -> Principal:
    """The signed-in user for CLI writes: env ARP_CLI_TOKEN looked up in the users file."""
    token = os.environ.get("ARP_CLI_TOKEN", "").strip()
    if not token:
        typer.echo("Set ARP_CLI_TOKEN to your user token (see config/users.example.json).", err=True)
        raise typer.Exit(1)
    try:
        user = load_users(settings.users_file).get(token)
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    if user is None:
        typer.echo("ARP_CLI_TOKEN does not match any user.", err=True)
        raise typer.Exit(1)
    return user
