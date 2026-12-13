"""ontology-context slice 2: theme_node_codes (a theme graph node linked to an official backbone code).

Spec: docs/superpowers/specs/2026-12-13-ontology-context.md. Idempotent (also as offline SQL): a table or index that
exists is left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0019_theme_node_codes
Revises: 0018_section_hits_observation
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_theme_node_codes"
down_revision: str | Sequence[str] | None = "0018_section_hits_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "theme_node_codes",
        sa.Column("code_id", sa.String(), nullable=False),
        sa.Column("taxonomy_id", sa.String(), nullable=False),
        sa.Column("taxonomy_version", sa.Integer(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("scheme", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("match", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("proposed_by", sa.String(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", sa.String(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("code_id"),
        sa.ForeignKeyConstraint(
            ["taxonomy_id", "taxonomy_version", "node_id"],
            ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version", "theme_graph_nodes.node_id"]),
        sa.CheckConstraint("match IN ('exact', 'broader', 'narrower', 'related')", name="ck_theme_node_codes_match"),
        sa.CheckConstraint("status IN ('proposed', 'approved', 'rejected')", name="ck_theme_node_codes_status"),
        sa.CheckConstraint("source IN ('seed', 'user')", name="ck_theme_node_codes_source"),
        sa.CheckConstraint("status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_by <> proposed_by)",
                           name="ck_theme_node_codes_four_eyes"),
        if_not_exists=True)
    op.create_index("ix_theme_node_codes_node", "theme_node_codes", ["taxonomy_id", "taxonomy_version", "node_id"],
                    if_not_exists=True)
    op.create_index(
        "uq_theme_node_codes_live", "theme_node_codes",
        ["taxonomy_id", "taxonomy_version", "node_id", "scheme", "code"],
        unique=True, postgresql_where=sa.text("status <> 'rejected'"), if_not_exists=True)


def downgrade() -> None:
    op.drop_table("theme_node_codes", if_exists=True)
