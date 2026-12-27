from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

import typer
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from arp.cli.company_graph import graph_app
from arp.config import get_settings
from arp.db.session import require_dsn

db_app = typer.Typer(
    help="Store setup: Postgres/pgvector (required, ARP_POSTGRES_DSN) and Alembic schema migrations."
)


def _upgrade_or_exit(dsn: str) -> None:
    """`upgrade_head`, with a refusal of revision 0001 (tables but no Alembic revision) or by a revision as a plain error line."""
    from arp.db.migrations import upgrade_head

    try:
        upgrade_head(dsn)
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    except DBAPIError as exc:  # a revision that refuses with its own message (0044 while vds_* rows are not in vote_*)
        typer.echo(str(exc.orig), err=True)
        raise typer.Exit(1) from exc


@db_app.command("vds-autoload-status")
def db_vds_autoload_status() -> None:
    """Prints what the worker's daily VDS load did per year: loaded (with counts), refused or failed (with the reason), or waiting."""
    import json

    from arp.db.json_document_repo import JsonDocumentRepo

    state = JsonDocumentRepo(require_dsn(get_settings()), "vds_autoload").get("last")
    typer.echo(json.dumps(state, indent=2) if state else "The daily VDS load has not run yet (it needs ARP_VDS_AUTO_LOAD=true).")


@db_app.command("repair-edited-facts")
def db_repair_edited_facts(apply: bool = typer.Option(False, "--apply", help="Write the changes; without it nothing is written.")) -> None:
    """Gives corrected values that were stored as text, without a canonical value, the number and canonical value a correction gets now."""
    from arp.db.observations import repair_edited_facts
    from arp.db.session import transaction

    with transaction(require_dsn(get_settings())) as session:
        n, left = repair_edited_facts(session, apply=apply)
    typer.echo(f"{'repaired' if apply else 'would repair'} {n} facts, {left} left as they are (no canonical value to make, or another period)"
               + ("" if apply else " (dry run: nothing written)"))


@db_app.command("init-postgres")
def db_init_postgres() -> None:
    """Brings the database to the Alembic head (`arp db upgrade`), copies the run files of runs made before
    their inputs, log and snapshots were database rows (`arp runs import-files`), then links legacy-keyed rows to
    companies registered since.

    Run it against a fresh database before the first start, and again after upgrading this codebase.
    It never drops anything; against an already-current database it changes nothing. `arp db
    check-postgres` reports what a database has without touching it."""
    settings = get_settings()
    from sqlalchemy import make_url

    from arp.cli._shared import _run_store
    from arp.db.company_rekey import rekey_company_ids
    from arp.db.engine import get_engine
    from arp.db.migrations import current_revision

    _upgrade_or_exit(settings.postgres_dsn)
    with get_engine(settings.postgres_dsn).begin() as conn:  # rows whose company was registered since
        rekey_company_ids(conn)
    from arp.db.run_files_import import import_run_files

    counts = import_run_files(settings.postgres_dsn, settings.runs_dir)  # runs made before their inputs were rows: idempotent
    from arp.stewardship.files_import import import_stewardship_files

    policies = import_stewardship_files(settings.postgres_dsn, settings.stewardship_streams_dir)  # policy versions, drafts, house setting
    exposures = sync_all_exposures(_run_store(), quiet=True)  # fills what runs made before the table existed
    typer.echo(f"Postgres schema ready at {make_url(settings.postgres_dsn).render_as_string(hide_password=True)}.")
    typer.echo(f"  Run files: {counts.summary()}")
    typer.echo(f"  Stewardship files: {policies.summary()}")
    for line in policies.skipped:
        typer.echo(f"    {line}")
    typer.echo(f"  Theme exposures: {exposures}")
    typer.echo(f"  Alembic revision: {current_revision(settings.postgres_dsn)}")


@db_app.command("check-postgres")
def db_check_postgres() -> None:
    """Reports whether a Postgres database matches what this codebase expects: the pgvector extension, the
    Alembic revision against the head, missing tables and columns, and drift this codebase won't fix on its
    own (a column the models no longer define, a nullability mismatch). Read-only: safe against production.
    Exits non-zero when the database is not current, so it can gate a deploy."""
    settings = get_settings()
    from sqlalchemy import make_url

    from arp.db.schema_check import schema_report

    report = schema_report(settings.postgres_dsn)
    typer.echo(f"Postgres schema at {make_url(settings.postgres_dsn).render_as_string(hide_password=True)}:")
    typer.echo(f"  pgvector extension: {'present' if report['vector_extension'] else 'MISSING'}")
    typer.echo(f"  alembic revision: {report['revision'] or 'none'} (head {report['head']})")
    typer.echo(f"  missing tables: {', '.join(report['missing_tables']) or 'none'}")
    typer.echo(f"  missing columns: {', '.join(report['missing_columns']) or 'none'}")
    for note in report["drift"]:
        typer.echo(f"  drift: {note}")
    for table, count in report["unmatched_company_rows"].items():
        typer.echo(f"  rows without a company: {table}={count} (matched by `arp db init-postgres` once the company exists)")
    if report["current"]:
        typer.echo("Current -- the database is at the Alembic head and has every table and column the models define.")
        return
    typer.echo("NOT current -- run `arp db init-postgres` to apply what's missing.", err=True)
    raise typer.Exit(1)


companies_app = typer.Typer(help="Company registry maintenance.")
db_app.add_typer(companies_app, name="companies")


@companies_app.command("merge")
def companies_merge(keep: str, drop: str) -> None:
    """Moves DROP's identifiers and every row that references it onto KEEP (both company UUIDs)."""
    from uuid import UUID

    from sqlalchemy.exc import DBAPIError

    from arp.core.auth import Principal
    from arp.db.session import transaction
    from arp.domains.data_hub.public import merge_companies

    try:
        with transaction() as session:
            merge_companies(session, UUID(keep), UUID(drop), Principal(user_id="cli", name="Command line", role="analyst"))
    except ValueError as exc:  # the pair cannot be merged; nothing was changed
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    except DBAPIError as exc:  # a table the merge does not know refuses the re-point; nothing was changed
        typer.echo(f"merge failed: {str(exc.orig).splitlines()[0]}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Merged {drop} into {keep}.")


@companies_app.command("repair-merged")
def companies_repair_merged(apply: bool = typer.Option(False, "--apply", help="Write the changes; without it nothing is written.")) -> None:
    """Moves rows that still name a merged-away company (chunks, text ids, runs filed after the merge) onto its survivor."""
    from arp.db.company_merge import repair
    from arp.db.session import transaction

    with transaction(require_dsn(get_settings())) as session:
        counts, self_merged = repair(session, apply=apply)
    for key, n in sorted(counts.items()):
        typer.echo(f"{key} {n}")
    for company_id in self_merged:
        typer.echo(f"self-merged: {company_id}")
    if not counts:
        typer.echo("nothing to repair")
    elif apply:
        typer.echo(f"repaired {sum(counts.values())} rows")
    else:
        typer.echo("dry run: nothing written")


@companies_app.command("link")
def companies_link() -> None:
    """Fills the empty company reference of vote, security, holding and engagement rows from their ISIN or parent row."""
    from arp.db.company_link import link_references
    from arp.db.session import transaction

    with transaction(require_dsn(get_settings())) as session:
        typer.echo(link_references(session))


@companies_app.command("classify")
def companies_classify(
    csv_path: Path = typer.Option(..., "--csv", help="Header ref,scheme,code,share_pct,basis,source; share_pct may be empty."),
) -> None:
    """Adds the CSV's classifications (a changed row closes the current one); all rows or none."""
    from arp.db.company_data import parse_classification_csv, write_classifications
    from arp.db.session import transaction

    try:
        with transaction(require_dsn(get_settings())) as session:
            rows = parse_classification_csv(session, csv_path)
            new, changed = write_classifications(session, rows, date.today())
    except (ValueError, csv.Error, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{len(rows)} rows, {new} new, {changed} changed")


@companies_app.command("import-strata")
def companies_import_strata(
    dataset: Path = typer.Option(..., "--dataset", help="A STRATA dataset.json or the extract of strata_extract.py."),
) -> None:
    """Registers the MSCI World constituents of a STRATA dataset with their GICS/NACE codes and financials."""
    import json

    from arp.db.session import transaction
    from arp.db.strata_import import import_strata

    try:
        data = json.loads(dataset.read_text(encoding="utf-8"))
        with transaction(require_dsn(get_settings())) as session:
            report = import_strata(session, data, date.today())
    except (OSError, ValueError, KeyError) as exc:
        typer.echo(f"cannot import {dataset}: {exc!r}", err=True)
        raise typer.Exit(1) from exc
    typer.echo("\n".join([*report.notes, report.line()]))


@companies_app.command("load-sec")
def companies_load_sec(
    company: list[str] = typer.Option([], "--company", help="A company: a UUID or SCHEME:value. Repeatable; default every company with an SEC number."),
    dry_run: Path | None = typer.Option(None, "--dry-run", help="Write every figure that would change to this CSV and store nothing."),
    report: Path | None = typer.Option(None, "--report", help="Write one line per company to this CSV: its status, newest year and gaps."),
) -> None:
    """Loads the key figures of SEC company facts in US dollars; the imported totals they replace are closed. Safe to repeat: a second run
    changes nothing, and one that was cut off carries on with the answers it has already fetched."""
    import asyncio

    from arp.cli._shared import _xbrl_source
    from arp.db.session import transaction
    from arp.domains.data_hub.public import sec_load, sec_run
    from arp.platform.sec_client import SecRefused

    dsn, source = require_dsn(get_settings()), _xbrl_source()
    with transaction(dsn) as session:
        companies = sec_load.companies(session, _company_ids(session, company))
    outcomes, refused = [], ""
    try:
        for outcome in sec_run.run(companies, lambda cik: asyncio.run(source.fetch_company_facts(cik)), lambda: transaction(dsn), store=dry_run is None):
            outcomes.append(outcome)
            if outcome.note:
                typer.echo(f"{outcome.company.name}: {outcome.status}: {outcome.note}")
            if len(outcomes) % 100 == 0:
                typer.echo(f"{len(outcomes)} of {len(companies)} companies")
    except SecRefused as exc:
        refused = str(exc)
    changes = [(o.company, change) for o in outcomes for change in o.changes]
    if dry_run is not None:
        sec_load.write_changes(dry_run, changes)
    if report is not None:
        sec_run.write_report(report, outcomes)
    for line in _ratings_on({field for o in outcomes for field in o.closed}):
        typer.echo(line)
    failed = sum(o.status == "failed" for o in outcomes)
    typer.echo(f"{len(outcomes)} companies, {len(changes)} figures {'would change' if dry_run else 'changed'}, {failed} failed")
    if refused:
        typer.echo(f"stopped after {len(outcomes)} of {len(companies)} companies: {refused}", err=True)
    if failed or refused:
        raise typer.Exit(1)


@companies_app.command("load-filings")
def companies_load_filings(
    company: list[str] = typer.Option([], "--company", help="A company: a UUID or SCHEME:value. Repeatable; default every company with an SEC number."),
    portfolio: list[str] = typer.Option([], "--portfolio", help="Only companies this portfolio holds. Repeatable."),
    texts: bool = typer.Option(False, "--texts", help="Also keep the narrative sections of the newest annual report."),
    since: datetime = typer.Option("2024-01-01", "--since", formats=["%Y-%m-%d"], help="Keep the filings from this day on."),
) -> None:
    """Keeps the list of each company's filings with SEC and, with --texts, the business, risk, legal and management sections of its newest
    annual report. Safe to repeat: an annual report already kept is not read again."""
    import asyncio

    import httpx
    from lxml.etree import ParserError

    from arp.cli._shared import _edgar_source
    from arp.db.session import transaction
    from arp.domains.data_hub.public import held_companies, sec_library, sec_load
    from arp.platform.sec_client import SecRefused

    dsn, source = require_dsn(get_settings()), _edgar_source()
    with transaction(dsn) as session:
        companies = sec_load.companies(session, _company_ids(session, company))
    if portfolio:
        today = date.today().isoformat()
        held = held_companies(dsn, [today], portfolio)[today].companies
        companies = [c for c in companies if str(c.id) in held]
    failed = 0
    for done, c in enumerate(companies, 1):
        try:
            count, read = asyncio.run(sec_library.load(dsn, source, c.cik, since=since.date(), texts=texts))
        except SecRefused as exc:
            typer.echo(f"stopped after {done - 1} of {len(companies)} companies: {exc}", err=True)
            raise typer.Exit(1) from None
        except (httpx.HTTPError, ValueError, ParserError) as exc:  # the last two: an answer or a filing that cannot be read, such as an empty one
            failed += 1
            typer.echo(f"{c.name}: failed: {type(exc).__name__}: {exc}")
            continue
        missing = ", ".join(f"{s.name} {s.status}" for s in read if s.status != "found")
        typer.echo(f"{c.name}: {count} filings" + (f"; {missing}" if missing else ""))
    typer.echo(f"{len(companies)} companies, {failed} failed")
    if failed:
        raise typer.Exit(1)


def _company_ids(session: Session, refs: list[str]) -> list[UUID]:
    from arp.db.company_view import resolve_ref

    ids = {ref: resolve_ref(session, ref) for ref in refs}
    if unknown := [ref for ref, company_id in ids.items() if company_id is None]:
        typer.echo(f"unknown company {', '.join(unknown)}", err=True)
        raise typer.Exit(1)
    return list(ids.values())


def _ratings_on(closed_fields: set[str]) -> list[str]:
    """A line per saved rating and metric whose imported field the load closes: a rating names its fields, so it would lose the values."""
    import json

    from arp.db.company_list import SEC_SOURCE, metric_of
    from arp.domains.transition.public import ratings

    imported = sorted(f for f in closed_fields if SEC_SOURCE not in f)
    out = []
    for rating in ratings.list_ratings() if imported else []:
        definition = json.dumps(rating["versions"][-1]["definition"])
        out += [f"Rating {rating['name']} uses {metric} from the imported dataset; switch it to SEC company facts"
                for metric in sorted({metric_of(f) for f in imported if f'"{f}"' in definition})]
    return out


@companies_app.command("export-universe")
def companies_export_universe(
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio id; its latest holdings date decides."),
    out: Path = typer.Option(..., "--out", help="The universe CSV `arp discover run --universe` reads."),
) -> None:
    """Writes the registry companies a portfolio holds as a universe CSV."""
    from arp.db.company_universe import UnknownPortfolio, write_universe
    from arp.db.session import transaction

    try:
        with transaction(require_dsn(get_settings())) as session:
            count = write_universe(session, portfolio, out)
    except (UnknownPortfolio, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{count} companies written to {out}")


@companies_app.command("filings-coverage")
def companies_filings_coverage(
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio id; its latest holdings date decides."),
    as_of: str = typer.Option("", "--as-of", help="YYYY-MM-DD; default today."),
    missing: Path | None = typer.Option(None, "--missing", help="Write name,isin,country of companies without a recent annual filing."),
) -> None:
    """Counts, per country, the portfolio's companies with an annual filing from the last 548 days."""
    from arp.db.company_universe import UnknownPortfolio, filings_coverage, write_missing
    from arp.db.session import transaction

    try:
        day = date.fromisoformat(as_of) if as_of else date.today()
    except ValueError as exc:
        typer.echo(f"--as-of must be YYYY-MM-DD, got {as_of}", err=True)
        raise typer.Exit(1) from exc
    try:
        with transaction(require_dsn(get_settings())) as session:
            lines, without = filings_coverage(session, portfolio, day)
            if missing is not None:
                write_missing(session, without, missing)
    except (UnknownPortfolio, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo("\n".join(lines))


@companies_app.command("enrich")
def companies_enrich(
    sec_submissions: Path | None = typer.Option(None, "--sec-submissions", help="Folder of SEC CIK##########.json files."),
    gleif_rr: Path | None = typer.Option(None, "--gleif-rr", help="CSV child_lei,parent_lei,relationship_type."),
    isic5: Path | None = typer.Option(None, "--isic5", help="ISIC Rev 5 structure CSV (isic_rev5_structure.csv)."),
    strata: Path | None = typer.Option(None, "--strata", help="The extract of strata_extract.py."),
) -> None:
    """Adds SIC and ISIC5 codes, GLEIF parents and STRATA supply edges that a stored filing confirms."""
    import json

    from arp.db import company_enrich as enrich
    from arp.db.session import transaction
    from arp.storage.document_store import DocumentContentStore

    settings = get_settings()
    today = date.today()
    sic = isic = parents = edges = dropped = 0
    try:
        with transaction(require_dsn(settings)) as session:
            if sec_submissions:
                sic = enrich.enrich_sic(session, sec_submissions, today)
            if isic5:
                isic = enrich.enrich_isic5(session, isic5, today)
            if gleif_rr:
                parents = enrich.enrich_parents(session, gleif_rr, today)
            if strata:
                store = DocumentContentStore(settings.document_store_dir, dsn=require_dsn(settings))
                edges, dropped = enrich.enrich_edges(
                    session, json.loads(strata.read_text(encoding="utf-8")),
                    lambda key: (found := store.latest(key)) and found[1].full_text)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        typer.echo(f"cannot enrich: {exc!r:.300}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{sic} sic, {isic} isic5, {parents} parents, {edges} edges ({dropped} dropped)")


@companies_app.command("show")
def companies_show(ref: str) -> None:
    """Prints a company's name, current classifications and supply or parent relations. REF: a UUID or SCHEME:value."""
    from arp.db.company_data import show_lines
    from arp.db.company_view import resolve_ref
    from arp.db.session import transaction

    with transaction(require_dsn(get_settings())) as session:
        if (company_id := resolve_ref(session, ref)) is None:
            typer.echo(f"unknown company {ref}", err=True)
            raise typer.Exit(1)
        typer.echo("\n".join(show_lines(session, company_id, date.today())))


db_app.add_typer(graph_app, name="graph")

exposures_app = typer.Typer(help="Company exposure per theme graph node, from finished theme runs.")
db_app.add_typer(exposures_app, name="exposures")


def _sync_one(run_id: str, run_store) -> tuple[str, int]:
    """Sync one run in its own transaction: the line to print and the exposures written. NotSynced goes up."""
    from arp.db.session import transaction
    from arp.domains.rd_lab import public as rd_lab

    with transaction(run_store.dsn) as session:
        counts = rd_lab.sync_run_exposures(session, run_store, run_id)
    return counts.line(run_id), counts.written


@exposures_app.command("sync")
def exposures_sync(
    run: str | None = typer.Option(None, "--run", help="Sync one theme run."),
    all_runs: bool = typer.Option(False, "--all", help="Sync every theme run, oldest first."),
) -> None:
    """Stores the company exposures of a finished theme run per theme graph node, replacing the run's earlier rows.
    Safe to repeat."""
    from arp.cli._shared import _run_store
    from arp.domains.rd_lab import public as rd_lab

    if (run is None) == (not all_runs):
        typer.echo("give --run or --all", err=True)
        raise typer.Exit(2)
    store = _run_store()
    if run is not None:
        try:
            typer.echo(_sync_one(run, store)[0])
        except rd_lab.NotSynced as exc:
            typer.echo(str(exc), err=exc.refused)
            raise typer.Exit(1 if exc.refused else 0) from exc
        return
    typer.echo(sync_all_exposures(store))


def sync_all_exposures(store, *, quiet: bool = False) -> str:
    """Syncs every theme run, oldest first, echoing one line per run unless `quiet`; returns the summary line."""
    from arp.db.session import transaction
    from arp.domains.rd_lab import public as rd_lab

    with transaction(store.dsn) as session:
        run_ids = rd_lab.theme_run_ids(session)
    synced = skipped = total = 0
    for run_id in run_ids:
        try:
            line, written = _sync_one(run_id, store)
        except rd_lab.NotSynced as exc:
            line, written = str(exc), None
        except Exception as exc:  # noqa: BLE001 - one run's failure must not stop the others
            line, written = f"run {run_id}: not synced: {exc}", None
        if not quiet:
            typer.echo(line)
        if written is None:
            skipped += 1
        else:
            synced, total = synced + 1, total + written
    return f"synced {synced} runs, {total} exposures; skipped {skipped} runs"


@db_app.command("audit-h2-report")
def db_audit_h2_report(out: Path = typer.Option(..., "--out", help="Folder for the two CSV files")) -> None:
    """Lists stored values the unit bugs of audit bundle H2 may have hit and how ratified ratings change now that
    they read the converted value. Read-only: it writes two CSV files into --out and nothing into the database."""
    from arp.domains.transition.audit_h2_report import write_report

    suspects, changed = write_report(out)
    typer.echo(f"{suspects} stored values to review: {out / 'suspect_values.csv'}")
    typer.echo(f"{changed} rating results that change: {out / 'rating_diff.csv'}")


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Apply all pending Alembic migrations up to `head`."""
    from arp.db.migrations import current_revision

    dsn = require_dsn(get_settings())
    _upgrade_or_exit(dsn)
    typer.echo(f"Alembic upgraded to {current_revision(dsn)}.")


@db_app.command("current")
def db_current() -> None:
    """Print the database's current Alembic migration revision."""
    from arp.db.migrations import current_revision

    rev = current_revision(require_dsn(get_settings()))
    typer.echo(rev or "unversioned")


@db_app.command("stamp-head")
def db_stamp_head() -> None:
    """Stamp an existing database at Alembic `head` without executing migration DDL."""
    from arp.db.migrations import current_revision, stamp_head

    dsn = require_dsn(get_settings())
    stamp_head(dsn)
    typer.echo(f"Alembic stamped at {current_revision(dsn)}.")
