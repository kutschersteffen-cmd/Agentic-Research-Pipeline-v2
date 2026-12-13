"""ontology-context slice 1: company_theme_exposures.

Spec: docs/superpowers/specs/2026-12-13-ontology-context.md. Idempotent (also as offline SQL): a table that exists is
left alone. Imports nothing from `arp`, so later model changes cannot change this revision.

Revision ID: 0019_company_theme_exposures
Revises: 0018_section_hits_observation
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_company_theme_exposures"
down_revision: str | Sequence[str] | None = "0018_section_hits_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SHARE = "{c} IS NULL OR ({c} >= 0 AND {c} <= 1)"


def upgrade() -> None:
    op.create_table(
        "company_theme_exposures",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("taxonomy_id", sa.String(), nullable=False),
        sa.Column("taxonomy_version", sa.Integer(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("activity_id", sa.String(), nullable=False),
        sa.Column("verdict", sa.String(), nullable=False),
        sa.Column("exposure_estimate", sa.String(), nullable=False),
        sa.Column("share", sa.Numeric(), nullable=True),
        sa.Column("share_low", sa.Numeric(), nullable=True),
        sa.Column("share_high", sa.Numeric(), nullable=True),
        sa.Column("basis", sa.String(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["runs.run_id"]),
        sa.ForeignKeyConstraint(
            ["taxonomy_id", "taxonomy_version", "node_id"],
            ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version", "theme_graph_nodes.node_id"]),
        sa.UniqueConstraint("run_id", "company_id", "node_id", name="uq_company_theme_exposures_run_company_node"),
        sa.CheckConstraint("verdict IN ('include', 'exclude', 'uncertain')", name="ck_company_theme_exposures_verdict"),
        sa.CheckConstraint("exposure_estimate IN ('pure_play', 'significant', 'minor', 'none')",
                           name="ck_company_theme_exposures_estimate"),
        sa.CheckConstraint(_SHARE.format(c="share"), name="ck_company_theme_exposures_share"),
        sa.CheckConstraint(_SHARE.format(c="share_low"), name="ck_company_theme_exposures_share_low"),
        sa.CheckConstraint(_SHARE.format(c="share_high"), name="ck_company_theme_exposures_share_high"),
        sa.CheckConstraint("share_low IS NULL OR share_high IS NULL OR share_low <= share_high",
                           name="ck_company_theme_exposures_range"),
        sa.CheckConstraint("basis IS NULL OR basis IN ('reported', 'catalogue', 'extracted', 'modelled', 'label')",
                           name="ck_company_theme_exposures_basis"),
        sa.CheckConstraint("role IS NULL OR role IN ('maker', 'supplier', 'adopter', 'operator', 'developer')",
                           name="ck_company_theme_exposures_role"),
        if_not_exists=True)
    op.create_index("ix_company_theme_exposures_company", "company_theme_exposures", ["company_id", "taxonomy_id"],
                    if_not_exists=True)


def downgrade() -> None:
    op.drop_table("company_theme_exposures", if_exists=True)
