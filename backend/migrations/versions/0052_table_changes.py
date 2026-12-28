"""Table changes: one counter per table that moves with every committed write, so a kept answer knows when it is out of date.

`table_changes` holds a few rows per table; their sum is the version of the table. The trigger `trg_table_changed` adds one
per transaction and table, whatever code or SQL wrote. It is part of that transaction, so a reader sees the new version
together with the new rows, never before or after them. Readers: `arp/db/table_versions.py`.

A transaction takes a row nobody else holds (`SKIP LOCKED`) or adds one: writers of one table never wait for each other. The
first number is random, so a table of counters that was emptied does not repeat old versions. All tables that exist here get
the trigger. A later revision that creates a table calls `SELECT arp_count_changes('<table>')`; answers that read a table
without it are not kept. Idempotent. Imports nothing from `arp`. The downgrade drops the triggers, the functions, the table and
the index `ix_company_facts_counted`, which this revision adds for the fact lists of the Engagement Desk and the ratings.

Revision ID: 0052_table_changes
Revises: 0051_green_bond_sign_off
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052_table_changes"
down_revision: str | Sequence[str] | None = "0051_green_bond_sign_off"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COUNT_CHANGE = """
CREATE OR REPLACE FUNCTION arp_count_change(counter text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    counted text := 'arp.counted_' || md5(counter);
    this_transaction text := pg_current_xact_id()::text;
BEGIN
    IF current_setting(counted, true) = this_transaction THEN RETURN; END IF;
    UPDATE table_changes SET changes = changes + 1 WHERE id = (
        SELECT id FROM table_changes WHERE table_name = counter ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED);
    IF NOT FOUND THEN
        INSERT INTO table_changes (table_name, changes) VALUES (counter, (random() * 1e12)::bigint);
    END IF;
    PERFORM set_config(counted, this_transaction, true);
END $$
"""

_TABLE_CHANGED = """
CREATE OR REPLACE FUNCTION arp_table_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM arp_count_change(TG_TABLE_NAME);
    RETURN NULL;
END $$
"""

# `app_documents` holds the documents of many features, so each namespace has a counter of its own: `app_documents:<namespace>`.
_DOCUMENTS_CHANGED = """
CREATE OR REPLACE FUNCTION arp_documents_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'TRUNCATE' THEN
        PERFORM arp_count_change(name) FROM (SELECT DISTINCT table_name AS name FROM table_changes WHERE table_name LIKE 'app_documents:%') names;
    ELSE
        PERFORM arp_count_change('app_documents:' || namespace) FROM (SELECT DISTINCT namespace FROM changed) namespaces;
    END IF;
    RETURN NULL;
END $$
"""

_DOCUMENT_TRIGGERS = [
    "CREATE OR REPLACE TRIGGER trg_documents_inserted AFTER INSERT ON app_documents REFERENCING NEW TABLE AS changed "
    "FOR EACH STATEMENT EXECUTE FUNCTION arp_documents_changed()",
    "CREATE OR REPLACE TRIGGER trg_documents_updated AFTER UPDATE ON app_documents REFERENCING NEW TABLE AS changed "
    "FOR EACH STATEMENT EXECUTE FUNCTION arp_documents_changed()",
    "CREATE OR REPLACE TRIGGER trg_documents_deleted AFTER DELETE ON app_documents REFERENCING OLD TABLE AS changed "
    "FOR EACH STATEMENT EXECUTE FUNCTION arp_documents_changed()",
    "CREATE OR REPLACE TRIGGER trg_documents_truncated AFTER TRUNCATE ON app_documents FOR EACH STATEMENT EXECUTE FUNCTION arp_documents_changed()",
]
# A counter per namespace that has documents, for TRUNCATE to find.
_COUNT_NAMESPACES = "SELECT arp_count_change('app_documents:' || namespace) FROM (SELECT DISTINCT namespace FROM app_documents) namespaces"

_COUNT_CHANGES = """
CREATE OR REPLACE FUNCTION arp_count_changes(target regclass) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE format('DROP TRIGGER IF EXISTS trg_table_changed ON %s', target);
    EXECUTE format('CREATE TRIGGER trg_table_changed AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON %s '
                   'FOR EACH STATEMENT EXECUTE FUNCTION arp_table_changed()', target);
END $$
"""

_ALL_TABLES = """
SELECT arp_count_changes(c.oid::regclass) FROM pg_class c
WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind = 'r' AND c.relname NOT IN ('table_changes', 'alembic_version')
"""


def upgrade() -> None:
    op.create_table(
        "table_changes",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("table_name", sa.Text, nullable=False),
        sa.Column("changes", sa.BigInteger, nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_table_changes_table", "table_changes", ["table_name", "id"], if_not_exists=True)
    op.create_index(  # how many companies have a fact, read from the index alone: 70 ms instead of 480 ms
        "ix_company_facts_counted", "company_facts", ["field_id", "company_id", "canonical_unit"], if_not_exists=True,
        postgresql_where=sa.text("valid_to IS NULL AND status IN ('auto_accepted', 'approved', 'edited')"))
    for function in (_COUNT_CHANGE, _TABLE_CHANGED, _DOCUMENTS_CHANGED, _COUNT_CHANGES):
        op.execute(function)
    op.execute(_ALL_TABLES)
    for trigger in _DOCUMENT_TRIGGERS:
        op.execute(trigger)
    op.execute(_COUNT_NAMESPACES)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS arp_table_changed() CASCADE")  # takes every trigger with it
    op.execute("DROP FUNCTION IF EXISTS arp_documents_changed() CASCADE")
    op.execute("DROP FUNCTION IF EXISTS arp_count_changes(regclass)")
    op.execute("DROP FUNCTION IF EXISTS arp_count_change(text)")
    op.drop_index("ix_company_facts_counted", table_name="company_facts", if_exists=True)
    op.drop_table("table_changes", if_exists=True)
