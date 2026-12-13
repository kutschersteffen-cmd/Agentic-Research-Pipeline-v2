"""theme-drivers slice 1: drivers and driver_links (a regulation, policy, technology or market change, and its
reviewed links to theme graph nodes or backbone codes).

Spec: docs/superpowers/specs/2026-12-13-theme-drivers.md. Idempotent (also as offline SQL): a table or index that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0024_drivers
Revises: 0023_jobs
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_drivers"
down_revision: str | Sequence[str] | None = "0023_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "drivers",
        sa.Column("driver_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("jurisdiction", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("stage_date", sa.Date(), nullable=True),
        sa.Column("source", postgresql.JSONB(), nullable=False),
        sa.Column("keywords", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("driver_id"),
        sa.CheckConstraint("kind IN ('regulation', 'policy', 'technology', 'market')", name="ck_drivers_kind"),
        sa.CheckConstraint("stage IN ('proposed', 'adopted', 'in_effect', 'ended')", name="ck_drivers_stage"),
        if_not_exists=True)
    op.create_table(
        "driver_links",
        sa.Column("link_id", sa.Text(), nullable=False),
        sa.Column("driver_id", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("taxonomy_id", sa.Text(), nullable=True),
        sa.Column("taxonomy_version", sa.Integer(), nullable=True),
        sa.Column("node_id", sa.Text(), nullable=True),
        sa.Column("scheme", sa.Text(), nullable=True),
        sa.Column("code", sa.Text(), nullable=True),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("mechanism", sa.Text(), nullable=False),
        sa.Column("band", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("proposed_by", sa.Text(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("link_id"),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.driver_id"]),
        sa.ForeignKeyConstraint(
            ["taxonomy_id", "taxonomy_version", "node_id"],
            ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version", "theme_graph_nodes.node_id"]),
        sa.CheckConstraint("target IN ('node', 'code')", name="ck_driver_links_target"),
        sa.CheckConstraint(
            "(target = 'node' AND taxonomy_id IS NOT NULL AND taxonomy_version IS NOT NULL AND node_id IS NOT NULL"
            " AND scheme IS NULL AND code IS NULL)"
            " OR (target = 'code' AND scheme IS NOT NULL AND code IS NOT NULL AND taxonomy_id IS NULL"
            " AND taxonomy_version IS NULL AND node_id IS NULL)", name="ck_driver_links_target_fields"),
        sa.CheckConstraint("direction IN ('positive', 'negative')", name="ck_driver_links_direction"),
        sa.CheckConstraint("mechanism IN ('demand', 'cost', 'supply', 'ban', 'subsidy', 'competition')",
                           name="ck_driver_links_mechanism"),
        sa.CheckConstraint("band IN ('weak', 'medium', 'strong')", name="ck_driver_links_band"),
        sa.CheckConstraint("status IN ('proposed', 'approved', 'rejected')", name="ck_driver_links_status"),
        sa.CheckConstraint("status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_by <> proposed_by)",
                           name="ck_driver_links_four_eyes"),
        if_not_exists=True)
    op.create_index("ix_driver_links_driver", "driver_links", ["driver_id"], if_not_exists=True)
    op.create_index(
        "uq_driver_links_node", "driver_links",
        ["driver_id", "taxonomy_id", "taxonomy_version", "node_id", "direction"],
        unique=True, postgresql_where=sa.text("target = 'node' AND status <> 'rejected'"), if_not_exists=True)
    op.create_index(
        "uq_driver_links_code", "driver_links", ["driver_id", "scheme", "code", "direction"],
        unique=True, postgresql_where=sa.text("target = 'code' AND status <> 'rejected'"), if_not_exists=True)


def downgrade() -> None:
    op.drop_table("driver_links", if_exists=True)
    op.drop_table("drivers", if_exists=True)
