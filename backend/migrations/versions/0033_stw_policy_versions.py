"""run-inputs-in-postgres slice 2: stewardship policy versions and their activation log.

Spec: docs/superpowers/specs/2026-12-20-run-inputs-in-postgres.md. Idempotent (a table or index that exists is left
alone). Imports nothing from `arp`. The downgrade drops both tables; the data is lost, the files are not written back.

Revision ID: 0033_stw_policy_versions
Revises: 0032_evidence_reindex
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0033_stw_policy_versions"
down_revision: str | Sequence[str] | None = "0032_evidence_reindex"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stw_policy_versions",
        sa.Column("policy_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("content", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("policy_id", "version"),
        if_not_exists=True)
    op.create_table(
        "stw_policy_activations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("policy_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("approved_by", sa.Text(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True)
    op.create_index("ix_stw_policy_activations_policy_id_id", "stw_policy_activations", ["policy_id", "id"], if_not_exists=True)


def downgrade() -> None:
    op.drop_table("stw_policy_activations")
    op.drop_table("stw_policy_versions")
