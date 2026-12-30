"""Downgrading 0002..0015 leaves the tables of `0001_baseline.sql` and their rows alone (a downgrade only drops what its
own revision added)."""

from __future__ import annotations

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, pool, text

from arp.db.migration_tables import baseline_tables
from arp.db.migrations import ALEMBIC_DIR, ALEMBIC_INI, alembic_config, current_revision, upgrade_head
from tests.test_schema_matches_orm import _differences

ROWS = {
    "desk_uploads": "INSERT INTO desk_uploads (id, chat_id, owner_id, filename, stored_path, size_bytes, sha256) VALUES (1, 1, 'o', 'f', 'p', 1, 's')",
    "boms": "INSERT INTO boms (bom_id, taxonomy_id, taxonomy_version, node_id, label) VALUES ('b', 't', 1, 'n', 'l')",
    "document_chunks": (
        "INSERT INTO document_chunks (chunk_id, doc_id, company_id, doc_type, content_key, parser_version, chunker_version, section_id,"
        " char_start, char_end, page, token_count, text) VALUES ('c', 'd', 'x', 't', 'k', 'p', 'v', 's', 0, 1, 1, 1, 'text')"
    ),
}


DROPPED_IN = "0056_one_company_id"  # drops legacy_companies, so the table is missing until this revision is taken back


def _chain_down_to_baseline() -> list[str]:
    """The revisions from head down to (not including) 0001, newest first."""
    script = ScriptDirectory.from_config(alembic_config("postgresql+psycopg://unused"))
    return [r.revision for r in script.walk_revisions("base", "heads")][:-1]


def test_every_downgrade_keeps_the_baseline_tables_and_their_rows(pg):  # AC-63, AC-64
    assert ALEMBIC_INI.is_file() and ALEMBIC_DIR.is_dir()
    engine = create_engine(pg, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("SET session_replication_role = replica"))  # the rows need no parents: only their survival matters
        for sql in ROWS.values():
            conn.execute(text(sql))
    missing = {"legacy_companies"}
    try:
        for revision in _chain_down_to_baseline():
            assert current_revision(pg) == revision
            command.downgrade(alembic_config(pg), "-1")
            if revision == DROPPED_IN:
                missing = set()
            with engine.connect() as conn:
                tables = set(inspect(conn).get_table_names())
                assert baseline_tables() - tables == missing, revision
                for table in ROWS:
                    assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, (revision, table)
    finally:
        upgrade_head(pg)
    assert _differences(pg) == []
