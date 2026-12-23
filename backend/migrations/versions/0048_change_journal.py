"""Change journal: a recorded change (a merge of two companies, later a release of data) can be undone row by row.

`data_changes` holds one row per change, `change_journal` every row it inserted, updated or deleted, with the row
before and after. The trigger `trg_change_journal` writes them, and only while the transaction has set
`arp.change_id` (`arp/db/change_journal.py`); every other write is as before. All tables that exist here get the
trigger. A later revision that creates a table calls `SELECT arp_journal_table('<table>')`.

The rows are written with times in UTC, whatever the session uses, because undo compares them as text.
JSON null and SQL NULL look alike in `to_jsonb(row)`, so the columns of the old row that held JSON null are listed.
Idempotent. Imports nothing from `arp`. The downgrade drops the triggers, both functions and both tables; no other
table changes.

Revision ID: 0048_change_journal
Revises: 0047_self_approved
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0048_change_journal"
down_revision: str | Sequence[str] | None = "0047_self_approved"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JOURNAL_ROW = """
CREATE OR REPLACE FUNCTION arp_journal_row() RETURNS trigger LANGUAGE plpgsql SET timezone = 'UTC' AS $$
DECLARE
    old_json jsonb; new_json jsonb; nulls text[] := '{}'; col text; is_json_null boolean;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        old_json := to_jsonb(OLD);
        FOR col IN SELECT attname FROM pg_attribute
                   WHERE attrelid = TG_RELID AND attnum > 0 AND NOT attisdropped AND atttypid = 'jsonb'::regtype LOOP
            IF old_json -> col = 'null'::jsonb THEN
                EXECUTE format('SELECT ($1).%I IS NOT NULL', col) INTO is_json_null USING OLD;
                IF is_json_null THEN nulls := nulls || col; END IF;
            END IF;
        END LOOP;
    END IF;
    IF TG_OP <> 'DELETE' THEN new_json := to_jsonb(NEW); END IF;
    INSERT INTO change_journal (change_id, table_name, op, old_row, new_row, old_json_nulls)
    VALUES (current_setting('arp.change_id')::uuid, TG_TABLE_NAME, left(TG_OP, 1), old_json, new_json, nulls);
    RETURN NULL;
END $$
"""

_JOURNAL_TABLE = """
CREATE OR REPLACE FUNCTION arp_journal_table(target regclass) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE format('DROP TRIGGER IF EXISTS trg_change_journal ON %s', target);
    EXECUTE format('CREATE TRIGGER trg_change_journal AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW '
                   'WHEN (coalesce(current_setting(''arp.change_id'', true), '''') <> '''') '
                   'EXECUTE FUNCTION arp_journal_row()', target);
END $$
"""

_ALL_TABLES = """
SELECT arp_journal_table(c.oid::regclass) FROM pg_class c
WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind = 'r'
  AND c.relname NOT IN ('data_changes', 'change_journal', 'jobs', 'alembic_version')
"""


def upgrade() -> None:
    op.create_table(
        "data_changes",
        sa.Column("change_id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("by_id", sa.Text, nullable=False),
        sa.Column("by_name", sa.Text, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("payload", pg.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
        sa.Column("undone_by_name", sa.Text),
        if_not_exists=True,
    )
    op.create_index("ix_data_changes_at", "data_changes", ["at"], if_not_exists=True)
    op.create_table(
        "change_journal",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("change_id", pg.UUID(as_uuid=True), sa.ForeignKey("data_changes.change_id"), nullable=False),
        sa.Column("table_name", sa.Text, nullable=False),
        sa.Column("op", sa.Text, nullable=False),
        sa.Column("old_row", pg.JSONB),
        sa.Column("new_row", pg.JSONB),
        sa.Column("old_json_nulls", pg.ARRAY(sa.Text), nullable=False, server_default=sa.text("'{}'::text[]")),
        if_not_exists=True,
    )
    op.create_index("ix_change_journal_change", "change_journal", ["change_id", "id"], if_not_exists=True)
    op.create_index("ix_change_journal_table", "change_journal", ["table_name", "id"], if_not_exists=True)
    op.execute(_JOURNAL_ROW)
    op.execute(_JOURNAL_TABLE)
    op.execute(_ALL_TABLES)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS arp_journal_row() CASCADE")  # takes every trigger with it
    op.execute("DROP FUNCTION IF EXISTS arp_journal_table(regclass)")
    op.drop_table("change_journal", if_exists=True)
    op.drop_table("data_changes", if_exists=True)
