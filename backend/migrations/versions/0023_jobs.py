"""postgres-job-engine slice 1: the `jobs` table (one queue for all background work).

Spec: docs/superpowers/specs/2026-12-13-postgres-job-engine.md. Idempotent (also as offline SQL): a table or index that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0023_jobs
Revises: 0021_vote_recommendations
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0023_jobs"
down_revision: str | Sequence[str] | None = "0021_vote_recommendations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUSES = "'queued', 'running', 'done', 'failed', 'cancelled'"


def _ts(name: str, *, default: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=not default, server_default=sa.func.now() if default else None)


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("params", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("run_id", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("batch_id", sa.Text(), nullable=True),
        sa.Column("batch_index", sa.Integer(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("lease_owner", sa.Text(), nullable=True),
        _ts("lease_expires_at"),
        _ts("heartbeat_at"),
        sa.Column("error", sa.Text(), nullable=True),
        _ts("created_at", default=True),
        _ts("started_at"),
        _ts("finished_at"),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.run_id"]),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_jobs_status"),
        if_not_exists=True)
    op.create_index("ix_jobs_queued", "jobs", ["created_at", "id"], postgresql_where=sa.text("status = 'queued'"), if_not_exists=True)
    op.create_index("ix_jobs_run_id", "jobs", ["run_id"], if_not_exists=True)
    op.create_index("ix_jobs_batch", "jobs", ["batch_id", "batch_index"], postgresql_where=sa.text("batch_id IS NOT NULL"),
                    if_not_exists=True)
    op.create_index("uq_jobs_active_run", "jobs", ["run_id"], unique=True,
                    postgresql_where=sa.text("status IN ('queued', 'running') AND run_id IS NOT NULL"), if_not_exists=True)


def downgrade() -> None:
    op.drop_table("jobs")
