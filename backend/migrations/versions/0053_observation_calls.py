"""Evidence chain: the model calls behind a stored value, and the stored value behind a published one.

New table `observation_calls` (`call_id` has no foreign key: the link outlives the call, which is deleted after
`trace_retention_days`) and the empty column `published_facts.observation_id`. No stored row changes. Idempotent. Imports
nothing from `arp`. The downgrade drops both.

Revision ID: 0053_observation_calls
Revises: 0052_table_changes
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053_observation_calls"
down_revision: str | Sequence[str] | None = "0052_table_changes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "observation_calls",
        sa.Column("observation_id", sa.BigInteger, sa.ForeignKey("field_observations.id", name="fk_observation_calls_observation_id"),
                  primary_key=True),
        sa.Column("call_id", sa.BigInteger, primary_key=True, autoincrement=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("model", sa.Text, nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_observation_calls_call_id", "observation_calls", ["call_id"], if_not_exists=True)
    op.execute("ALTER TABLE published_facts ADD COLUMN IF NOT EXISTS observation_id BIGINT "
               "CONSTRAINT fk_published_facts_observation_id REFERENCES field_observations (id)")
    op.create_index("ix_published_facts_observation_id", "published_facts", ["observation_id"], if_not_exists=True)
    op.execute("SELECT arp_journal_table('observation_calls')")
    op.execute("SELECT arp_count_changes('observation_calls')")


def downgrade() -> None:
    op.execute("ALTER TABLE published_facts DROP COLUMN IF EXISTS observation_id")
    op.drop_table("observation_calls", if_exists=True)
