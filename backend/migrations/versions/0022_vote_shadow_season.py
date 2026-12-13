"""stewardiq-stewardos slice 1b (shadow season): meeting dates, fiscal period on facts, meeting freezes, disagreement
classes, the N-PX row ledger and provider recommendations, and the `vote_decision:` field ids.

Spec: docs/superpowers/specs/2026-12-12-stewardiq-stewardos.md, amendment 2026-12-13. Idempotent (also as offline
SQL): a table, column or index that exists is left alone. Imports nothing from `arp`.

Revision ID: 0022_vote_shadow_season
Revises: 0021_vote_recommendations
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0022_vote_shadow_season"
down_revision: str | Sequence[str] | None = "0021_vote_recommendations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FIELD_ID = "[a-z][a-z0-9_]*|prov:[a-z0-9_]+:[a-z0-9_]+|theme:[^:[:space:]]+|vote:[^:[:space:]]+:[^:[:space:]]+"
_COLUMNS = (
    ("vote_meetings", "record_date", "DATE"),
    ("vote_meetings", "cutoff_at", "TIMESTAMPTZ"),
    ("vote_meetings", "market_tz", "TEXT"),
    ("vote_governance_facts", "fiscal_period", "TEXT"),
)


def _field_check(pattern: str, *, not_valid: bool = False) -> None:
    op.execute("ALTER TABLE fields DROP CONSTRAINT IF EXISTS ck_fields_field_id")
    op.execute(f"ALTER TABLE fields ADD CONSTRAINT ck_fields_field_id CHECK (field_id ~ '^({pattern})$')" + (" NOT VALID" if not_valid else ""))


def upgrade() -> None:
    for table, column, kind in _COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}")
    _field_check(_FIELD_ID + "|vote_decision:[^:[:space:]]+:[^:[:space:]]+")
    op.create_table(
        "vote_meeting_freezes",
        sa.Column("meeting_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("frozen_by", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reopened_by", sa.Text(), nullable=True),
        sa.Column("reopen_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("meeting_id", "version"),
        sa.ForeignKeyConstraint(["meeting_id"], ["vote_meetings.meeting_id"]),
        if_not_exists=True)
    op.create_table(
        "vote_shadow_disagreements",
        sa.Column("item_id", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("proposed_class", sa.Text(), nullable=False),
        sa.Column("proposed_by", sa.Text(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("fact_id", sa.Text(), nullable=True),
        sa.Column("document_id", sa.Text(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("decided_class", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("item_id", "source", "version"),
        sa.ForeignKeyConstraint(["item_id"], ["vote_items.item_id"]),
        sa.ForeignKeyConstraint(["fact_id"], ["vote_governance_facts.fact_id"]),
        sa.ForeignKeyConstraint(["document_id"], ["vote_documents.document_id"]),
        if_not_exists=True)
    op.create_table(
        "vote_npx_rows",
        sa.Column("file", sa.Text(), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("decision_id", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("file", "line"),
        sa.ForeignKeyConstraint(["decision_id"], ["vote_decisions.decision_id"]),
        if_not_exists=True)
    op.create_index("ix_vote_npx_rows_decision_id", "vote_npx_rows", ["decision_id"], if_not_exists=True)
    op.create_table(
        "vote_provider_recommendations",
        sa.Column("file", sa.Text(), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("isin", sa.Text(), nullable=True),
        sa.Column("meeting_date", sa.Date(), nullable=True),
        sa.Column("proposal_text", sa.Text(), nullable=True),
        sa.Column("recommendation", sa.Text(), nullable=True),
        sa.Column("item_id", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("file", "line"),
        sa.ForeignKeyConstraint(["item_id"], ["vote_items.item_id"]),
        if_not_exists=True)
    op.create_index("ix_vote_provider_recommendations_item_id", "vote_provider_recommendations", ["item_id"], if_not_exists=True)


def downgrade() -> None:
    for table in ("vote_provider_recommendations", "vote_npx_rows", "vote_shadow_disagreements", "vote_meeting_freezes"):
        op.drop_table(table, if_exists=True)
    _field_check(_FIELD_ID, not_valid=True)  # rows with a `vote_decision:` id, if any, stay and are not re-checked
    for table, column, _ in reversed(_COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")
