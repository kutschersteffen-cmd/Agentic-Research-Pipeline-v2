"""postgres-job-engine slice 4: a run's log, snapshots and per-company traces in Postgres (`run_log`, `run_snapshots`, `run_traces`).

Spec: docs/superpowers/specs/2026-12-13-postgres-job-engine.md. Idempotent (also as offline SQL): a table or index that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0025_run_artifacts
Revises: 0024_drivers
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0025_run_artifacts"
down_revision: str | Sequence[str] | None = "0024_drivers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _run_id() -> sa.Column:
    return sa.Column("run_id", sa.Text(), sa.ForeignKey("runs.run_id", ondelete="CASCADE"), nullable=False)


def _saved_at() -> sa.Column:
    return sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "run_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        _run_id(),
        sa.Column("stream", sa.Text(), nullable=False),
        sa.Column("body", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("stream IN ('events', 'live_log', 'restatements')", name="ck_run_log_stream"),
        if_not_exists=True)
    op.create_index("ix_run_log_run_stream", "run_log", ["run_id", "stream", "id"], if_not_exists=True)
    op.create_table(
        "run_snapshots",
        _run_id(),
        sa.Column("snapshot_id", sa.Text(), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        _saved_at(),
        sa.PrimaryKeyConstraint("run_id", "snapshot_id"),
        if_not_exists=True)
    op.create_table(
        "run_traces",
        _run_id(),
        sa.Column("company_key", sa.Text(), nullable=False),
        sa.Column("trace", JSONB(), nullable=False),
        _saved_at(),
        sa.PrimaryKeyConstraint("run_id", "company_key"),
        if_not_exists=True)


def downgrade() -> None:
    op.drop_table("run_traces")
    op.drop_table("run_snapshots")
    op.drop_table("run_log")
