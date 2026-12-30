"""Shared setup for the opt-in Postgres suites.

Every one of them points at the same scratch database, and several assert
on *unfiltered* queries -- "total market value by sector across all
portfolios" is exactly the question the relational backend exists to
answer, so narrowing those assertions to the rows one test happens to have
written would stop testing the thing. That makes an empty starting state
part of each test's setup, not just polite cleanup: one row left behind by
another suite (or by a developer's manual `arp` command against the same
scratch database) silently changes a total.

So `reset_postgres_tables` is called before *and* after each such test.
Truncating rather than dropping keeps the schema (and its Alembic revision)
intact, which is what the tests are running against.
"""

from __future__ import annotations

from contextlib import contextmanager

# The tables an identity sequence belongs to, for the sequences that were used since the last RESTART IDENTITY.
_USED_SEQUENCE_TABLES = """
    SELECT t.relname FROM pg_sequences ps
    JOIN pg_class s ON s.relname = ps.sequencename
    JOIN pg_namespace ns ON ns.oid = s.relnamespace AND ns.nspname = ps.schemaname
    JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
    JOIN pg_class t ON t.oid = d.refobjid
    WHERE ps.last_value IS NOT NULL"""


def reset_postgres_tables(dsn: str) -> None:
    """Empties every table the models define, leaving the schema in place. `alembic_version` is not a model table,
    so it stays. Only the tables that hold rows, or whose identity sequence moved (a rolled-back insert does that),
    are truncated: with 145 tables, truncating all of them took 0.3 s per test and the rest of the test often
    wrote to three."""
    from psycopg.errors import DeadlockDetected
    from sqlalchemy import inspect, text
    from sqlalchemy.exc import OperationalError

    import arp.db.models  # noqa: F401  (register every table on Base)
    from arp.db import runs
    from arp.db.engine import get_engine
    from arp.db.postgres_models import Base

    runs.clear_check_rows_kept()  # RESTART IDENTITY below reuses result ids, which the kept copies are keyed on

    def empty_tables() -> None:
        with get_engine(dsn).begin() as conn:
            existing = set(inspect(conn).get_table_names())
            names = [t.name for t in Base.metadata.sorted_tables if t.name in existing]
            if not names:
                return
            # A write another connection still has open (a thread the test started) would be missed by the row check below;
            # TRUNCATE used to wait for it. SHARE MODE waits the same way and lets this connection read.
            conn.execute(text(f"LOCK TABLE {', '.join(names)} IN SHARE MODE"))
            has_rows = " UNION ALL ".join(f"SELECT '{n}' WHERE EXISTS (SELECT 1 FROM {n})" for n in names)
            dirty = {row[0] for row in conn.execute(text(has_rows))} | {row[0] for row in conn.execute(text(_USED_SEQUENCE_TABLES))}
            dirty &= set(names)
            if dirty:
                conn.execute(text(f"TRUNCATE {', '.join(n for n in names if n in dirty)} RESTART IDENTITY CASCADE"))

    try:
        empty_tables()
    except OperationalError as exc:
        # A heartbeat thread of the test before can hold one table and want another. Postgres then ends one of the two.
        if not isinstance(exc.orig, DeadlockDetected):
            raise
        empty_tables()


def pg_dsn() -> str:
    """The test database DSN, for helpers that build a RunStore outside a test's signature.
    Set by the `pg` fixture, which the calling test must use."""
    import os

    return os.environ["ARP_POSTGRES_DSN"]


def replace_results(store, run_id: str, rows: list[dict]) -> None:
    """Overwrites a run's result rows -- what tests that edited results.jsonl by hand now do."""
    from sqlalchemy import delete

    from arp.db.models import RunResult
    from arp.db.session import transaction

    with transaction(store.dsn) as s:
        s.execute(delete(RunResult).where(RunResult.run_id == run_id))
    for row in rows:
        store.append_result(run_id, row)


def edit_results(store, run_id: str, old: str, new: str, count: int = -1) -> None:
    """`str.replace` over a run's result rows as JSON text -- the old results.jsonl hand edit."""
    import json

    replace_results(store, run_id, json.loads(json.dumps(store.read_results(run_id)).replace(old, new, count)))


def forget_companies(store, run_id: str) -> None:
    """A run as if save_companies never ran (runs from before stored inputs)."""
    from sqlalchemy import delete, update

    from arp.db.models import Run, RunCompany
    from arp.db.session import transaction

    with transaction(store.dsn) as s:
        s.execute(delete(RunCompany).where(RunCompany.run_id == run_id))
        s.execute(update(Run).where(Run.run_id == run_id).values(companies_saved_at=None))


def leave_stewardiq_voice(dsn: str) -> None:
    """stewardiq-voice-schema-design D2: `0004_stewardiq_voice` is not idempotent, so a test that stamps an earlier
    revision on the shared database and upgrades again first steps back to `0005_transition_workbench`. Later
    revisions' downgrades drop tables, so such a test ends with `rebuild_database`. A no-op at any revision before
    0004."""
    from alembic import command
    from alembic.script import ScriptDirectory

    from arp.db.migrations import alembic_config, current_revision

    cfg = alembic_config(dsn)
    at_or_after_0004 = {r.revision for r in ScriptDirectory.from_config(cfg).iterate_revisions("heads", "0004_stewardiq_voice")}
    if current_revision(dsn) in at_or_after_0004:
        command.downgrade(cfg, "0005_transition_workbench")


def rebuild_database(dsn: str) -> None:
    """Drops the test database, creates it again and runs `upgrade_head`: what a test that downgraded or re-stamped
    the shared database ends with, so the tests that follow find every table."""
    from sqlalchemy import create_engine, make_url, pool, text

    from arp.db.migrations import upgrade_head

    url = make_url(dsn)
    admin = create_engine(url.set(database="postgres"), poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()
    upgrade_head(dsn)


@contextmanager
def fresh_database(dsn: str, *, template: str | None = None):
    """Yields the DSN of a new database on the same server (empty, or a copy of the database named `template`),
    dropped again afterwards: for tests that must not touch the shared one."""
    import uuid

    from sqlalchemy import create_engine, make_url, pool, text

    from arp.db.engine import get_engine

    name = f"arp_t_{uuid.uuid4().hex[:10]}"
    admin = create_engine(dsn, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    fresh = make_url(dsn).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}" + (f" TEMPLATE {template}" if template else "")))
    try:
        yield fresh
    finally:
        get_engine(fresh).dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def seed_taxonomy_json(dsn: str, taxonomy_id: str, data: dict, version: int = 1) -> None:
    """A taxonomy version exactly as the given JSON (an old file format included), and the pointer to it."""
    from arp.storage.taxonomy_store import TaxonomyStore

    store = TaxonomyStore(dsn)
    store._versions_repo.put_if_absent(f"{taxonomy_id}:v{version}", data)
    store._latest_repo.put(taxonomy_id, {"latest_version": version})


def seed_taxonomy_folder(dsn: str, folder) -> None:
    """Every `<taxonomy_id>/v<n>.json` under `folder` as stored versions, each taxonomy's pointer at its highest."""
    import json

    for taxonomy in sorted(p for p in folder.iterdir() if p.is_dir()):
        versions = sorted(taxonomy.glob("v*.json"), key=lambda p: int(p.stem[1:]))
        for path in versions:
            seed_taxonomy_json(dsn, taxonomy.name, json.loads(path.read_text()), int(path.stem[1:]))


def registry_id(dsn: str, older_id: str) -> str:
    """The company id portfolio values, securities and answers carry for a company a test saved as `older_id`."""
    from sqlalchemy.orm import Session

    from arp.db.companies import registry_ids
    from arp.db.engine import get_engine

    with Session(get_engine(dsn)) as session:
        return str(registry_ids(session, [older_id])[older_id])
