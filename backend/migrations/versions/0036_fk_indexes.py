"""fk-indexes: an index on the foreign keys that had none, on the tables that hold or will hold rows (audit B4-07, H12).

A foreign key without an index is a sequential scan for a lookup by the key, for a delete of the parent row and for the
company merge, which updates every company key (`vote_decisions` 59,786 rows, `holdings` 21,480 on the demo pack). 29 of
the 66 unindexed keys get one: those of tables with rows on the demo pack, and the keys of the logs and run tables
that grow with every run (company, run, review item). Tiny lookup tables (theme graph, stewardship objectives) are left out. Idempotent
(`IF NOT EXISTS`); the downgrade drops them. The names are the ones the ORM gives (`ix_<table>_<column>`), so there is
no drift. Imports nothing from `arp`.

Revision ID: 0036_fk_indexes
Revises: 0035_vds_neutral_vote_column
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0036_fk_indexes"
down_revision: str | Sequence[str] | None = "0035_vds_neutral_vote_column"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = (
    ("company_relations", "object_id"),
    ("run_companies", "company_id"),
    ("run_results", "company_id"),
    ("run_errors", "company_id"),
    ("run_errors", "run_id"),
    ("run_held_documents", "company_id"),
    ("field_observations", "run_id"),
    ("value_citations", "doc_id"),
    ("review_items", "company_id"),
    ("review_items", "observation_id"),
    ("review_item_observations", "observation_id"),
    ("review_decisions", "review_item_id"),
    ("review_decisions", "run_id"),
    ("review_cosigns", "review_item_id"),
    ("review_cosigns", "run_id"),
    ("company_facts", "field_id"),
    ("company_facts", "observation_id"),
    ("company_facts", "decision_id"),
    ("securities", "company_id"),
    ("securities", "company_uuid"),
    ("security_resolutions", "company_uuid"),
    ("holdings", "security_id"),
    ("holdings", "company_id"),
    ("releases", "company_id"),
    ("fact_events", "company_id"),
    ("stw_client_exceptions", "company_uuid"),
    ("vote_decisions", "company_uuid"),
    ("stage_events", "company_id"),
    ("model_calls", "company_id"),
)


def upgrade() -> None:
    # the whole upgrade is one transaction and each index blocks writes to its table until it commits: give up rather
    # than queue behind a long transaction of a running worker (stop `arp worker run` before upgrading)
    op.execute("SET LOCAL lock_timeout = '10s'")
    for table, column in _INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})")


def downgrade() -> None:
    for table, column in _INDEXES:
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_{column}")
