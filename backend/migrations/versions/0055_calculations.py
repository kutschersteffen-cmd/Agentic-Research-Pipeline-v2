"""Calculation workbench: a project's calculations, their released versions, single cases and stored results.

Four new tables (spec calculation-workbench, slice 2) and the index `uq_jobs_queued_calculations` on `jobs`: a project has at most one
queued `project_calculations` job. No existing table changes. Idempotent. Imports nothing from `arp`.
The downgrade drops the index and the four tables with their rows.

Revision ID: 0055_calculations
Revises: 0054_company_graph
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0055_calculations"
down_revision: str | Sequence[str] | None = "0054_company_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("calculations", "calculation_versions", "calculation_cases", "calculation_results")


def upgrade() -> None:
    op.create_table(
        "calculations",
        sa.Column("calculation_id", sa.Text, primary_key=True),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("field_id", sa.Text, nullable=False),
        sa.Column("addon_id", sa.Text),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("rev", sa.Integer, nullable=False, server_default=sa.text("1")),
        sa.Column("draft", pg.JSONB),
        sa.Column("suggestion", pg.JSONB),
        sa.Column("released_version", sa.Integer),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        if_not_exists=True,
    )
    op.create_index("uq_calculations_field", "calculations", ["project_id", "field_id"], unique=True,
                    postgresql_where=sa.text("removed_at IS NULL"), if_not_exists=True)
    op.create_table(
        "calculation_versions",
        sa.Column("calculation_id", sa.Text, sa.ForeignKey("calculations.calculation_id"), primary_key=True),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("body", pg.JSONB, nullable=False),
        sa.Column("released_by", sa.Text, nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        if_not_exists=True,
    )
    op.create_table(
        "calculation_cases",
        sa.Column("case_id", sa.Text, primary_key=True),
        sa.Column("calculation_id", sa.Text, sa.ForeignKey("calculations.calculation_id"), nullable=False),
        sa.Column("company_id", sa.Text, nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("author_id", sa.Text),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("body", pg.JSONB, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("decided_by", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("state IN ('suggested', 'proposed', 'approved', 'rejected', 'withdrawn', 'ended')", name="ck_calculation_cases_state"),
        if_not_exists=True,
    )
    for state in ("proposed", "approved"):
        op.create_index(f"uq_calculation_cases_{state}", "calculation_cases", ["calculation_id", "company_id", "year"], unique=True,
                        postgresql_where=sa.text(f"state = '{state}'"), if_not_exists=True)
    op.create_table(
        "calculation_results",
        sa.Column("result_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("calculation_id", sa.Text, sa.ForeignKey("calculations.calculation_id"), nullable=False),
        sa.Column("company_id", sa.Text, nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("case_id", sa.Text),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("result", pg.JSONB, nullable=False),
        sa.Column("watched", pg.JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("replaced_at", sa.DateTime(timezone=True)),
        if_not_exists=True,
    )
    op.create_index("uq_calculation_results_current", "calculation_results", ["calculation_id", "company_id", "year"], unique=True,
                    postgresql_where=sa.text("replaced_at IS NULL"), if_not_exists=True)
    op.create_index("uq_jobs_queued_calculations", "jobs", [sa.text("(params->>'project_id')")], unique=True,
                    postgresql_where=sa.text("kind = 'project_calculations' AND status = 'queued'"), if_not_exists=True)
    for table in _TABLES:
        op.execute(sa.text(f"SELECT arp_journal_table('{table}')"))
        op.execute(sa.text(f"SELECT arp_count_changes('{table}')"))


def downgrade() -> None:
    op.drop_index("uq_jobs_queued_calculations", table_name="jobs", if_exists=True)
    for table in reversed(_TABLES):
        op.drop_table(table, if_exists=True)
