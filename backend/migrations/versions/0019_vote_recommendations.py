"""stewardiq-stewardos slice 1: vote_documents, vote_governance_facts, vote_recommendations and the hash-chained
vote_recommendation_events.

Spec: docs/superpowers/specs/2026-12-12-stewardiq-stewardos.md. Idempotent (also as offline SQL): a table or index
that exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0019_vote_recommendations
Revises: 0018_section_hits_observation
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0019_vote_recommendations"
down_revision: str | Sequence[str] | None = "0018_section_hits_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _now() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "vote_documents",
        sa.Column("document_id", sa.Text(), nullable=False),
        sa.Column("company_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("form", sa.Text(), nullable=True),
        sa.Column("filed_at", sa.Date(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        _now(),
        sa.PrimaryKeyConstraint("document_id"),
        sa.ForeignKeyConstraint(["company_id"], ["stw_companies.company_id"]),
        if_not_exists=True)
    op.create_index("ix_vote_documents_company_id", "vote_documents", ["company_id"], if_not_exists=True)
    op.create_table(
        "vote_governance_facts",
        sa.Column("fact_id", sa.Text(), nullable=False),
        sa.Column("meeting_id", sa.Text(), nullable=False),
        sa.Column("director_name", sa.Text(), nullable=True),
        sa.Column("fact_key", sa.Text(), nullable=False),
        sa.Column("value_num", sa.Float(), nullable=True),
        sa.Column("value_bool", sa.Boolean(), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("document_id", sa.Text(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("grounded", sa.Boolean(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        _now(),
        sa.PrimaryKeyConstraint("fact_id"),
        sa.ForeignKeyConstraint(["meeting_id"], ["vote_meetings.meeting_id"]),
        sa.ForeignKeyConstraint(["document_id"], ["vote_documents.document_id"]),
        if_not_exists=True)
    op.create_index("ix_vote_governance_facts_meeting_id", "vote_governance_facts", ["meeting_id"], if_not_exists=True)
    op.create_table(
        "vote_recommendations",
        sa.Column("rec_id", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Text(), nullable=False),
        sa.Column("meeting_id", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.Column("item_kind", sa.Text(), nullable=False),
        sa.Column("director_name", sa.Text(), nullable=True),
        sa.Column("policy_direction", sa.Text(), nullable=False),
        sa.Column("final_direction", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("trace", JSONB(), nullable=False),
        sa.Column("evaluated_by", sa.Text(), nullable=False),
        sa.Column("override_by", sa.Text(), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("approved_by", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("rec_id"),
        sa.ForeignKeyConstraint(["item_id"], ["vote_items.item_id"]),
        sa.ForeignKeyConstraint(["meeting_id"], ["vote_meetings.meeting_id"]),
        sa.UniqueConstraint("item_id", name="uq_vote_recommendations_item_id"),
        if_not_exists=True)
    op.create_index("ix_vote_recommendations_meeting_id", "vote_recommendations", ["meeting_id"], if_not_exists=True)
    op.create_index("ix_vote_recommendations_status", "vote_recommendations", ["status"], if_not_exists=True)
    op.create_table(
        "vote_recommendation_events",
        sa.Column("event_id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("rec_id", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("actor_role", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("before", JSONB(), nullable=True),
        sa.Column("after", JSONB(), nullable=False),
        sa.Column("prev_hash", sa.Text(), nullable=False),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
        if_not_exists=True)
    op.create_index("ix_vote_recommendation_events_rec_id", "vote_recommendation_events", ["rec_id"], if_not_exists=True)


def downgrade() -> None:
    for table in ("vote_recommendation_events", "vote_recommendations", "vote_governance_facts", "vote_documents"):
        op.drop_table(table, if_exists=True)
