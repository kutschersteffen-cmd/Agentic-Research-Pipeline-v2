"""Green Bonds: terms of a bond, reported figures per bond, issue year or green portfolio, dated lists, calculations.

Seven new tables; no existing table changes. `impact_figures` only takes new rows: a trigger refuses to change or delete
one, so a calculation made earlier can be followed to the figures it used.
Idempotent. Imports nothing from `arp`. The downgrade drops the seven tables and the trigger function.

Revision ID: 0050_green_bond_impact
Revises: 0049_voice_fir_grid
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0050_green_bond_impact"
down_revision: str | Sequence[str] | None = "0049_voice_fir_grid"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("bond_terms", "impact_pools", "impact_pool_bonds", "impact_figures", "impact_figure_checks", "bond_lists", "impact_calculations")

_ONLY_ADDED = """
CREATE OR REPLACE FUNCTION arp_impact_figures_only_added() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'impact_figures only takes new rows: add the next version of the figure';
END $$
"""


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _bond_and_pool_tables() -> None:
    op.create_table(
        "bond_terms",
        sa.Column("security_id", sa.Text, sa.ForeignKey("securities.security_id"), primary_key=True),
        sa.Column("coupon_pct", sa.Float),
        sa.Column("issue_year", sa.Integer),
        sa.Column("maturity", sa.Text),
        sa.Column("issue_size", sa.Float),
        sa.Column("green_label", sa.Text),
        sa.Column("source", sa.Text),
        if_not_exists=True,
    )
    op.create_table(
        "impact_pools",
        sa.Column("pool_id", sa.Text, primary_key=True),
        sa.Column("company_id", pg.UUID(as_uuid=True), sa.ForeignKey("companies.id", name="fk_impact_pools_company_id"), nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("level", sa.Text, nullable=False),
        sa.Column("report_state", sa.Text, nullable=False),
        sa.Column("allocated_share", sa.Float, nullable=False, server_default=sa.text("1")),
        sa.Column("note", sa.Text),
        sa.CheckConstraint("level IN ('bond', 'issue_year', 'portfolio')", name="ck_impact_pools_level"),
        sa.CheckConstraint("report_state IN ('read', 'not_accessible', 'not_found')", name="ck_impact_pools_report_state"),
        if_not_exists=True,
    )
    op.create_index("ix_impact_pools_company", "impact_pools", ["company_id"], if_not_exists=True)
    op.create_table(
        "impact_pool_bonds",
        sa.Column("pool_id", sa.Text, sa.ForeignKey("impact_pools.pool_id"), primary_key=True),
        sa.Column("security_id", sa.Text, sa.ForeignKey("securities.security_id"), primary_key=True),
        sa.Column("relation", sa.Text, nullable=False),
        sa.Column("note", sa.Text),
        sa.CheckConstraint("relation IN ('covers', 'older_bond')", name="ck_impact_pool_bonds_relation"),
        if_not_exists=True,
    )
    op.create_index("ix_impact_pool_bonds_security", "impact_pool_bonds", ["security_id"], if_not_exists=True)


def _figures_table() -> None:
    op.create_table(
        "impact_figures",
        sa.Column("figure_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("ref", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("pool_id", sa.Text, sa.ForeignKey("impact_pools.pool_id"), nullable=False),
        sa.Column("field", sa.Text, nullable=False),
        sa.Column("value", sa.Float),
        sa.Column("value_text", sa.Text),
        sa.Column("unit", sa.Text),
        sa.Column("currency", sa.Text),
        sa.Column("year", sa.Integer),
        sa.Column("yearly", sa.Boolean),
        sa.Column("timing", sa.Text),
        sa.Column("label", sa.Text),
        sa.Column("category", sa.Text),
        sa.Column("region", sa.Text),
        sa.Column("whole_project", sa.Boolean),
        sa.Column("financing_share", sa.Float),
        sa.Column("allocated_amount", sa.Float),
        sa.Column("reference_amount", sa.Float),
        sa.Column("reference_currency", sa.Text),
        sa.Column("left_out", sa.Text),
        sa.Column("document", sa.Text, nullable=False),
        sa.Column("document_url", sa.Text),
        sa.Column("page", sa.Integer, nullable=False),
        sa.Column("quote", sa.Text, nullable=False),
        sa.Column("changed_in_arp", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("added_by", sa.Text, nullable=False),
        _now("added_at"),
        sa.UniqueConstraint("ref", "version", name="uq_impact_figures_ref_version"),
        sa.CheckConstraint("value IS NOT NULL OR value_text IS NOT NULL", name="ck_impact_figures_value"),
        if_not_exists=True,
    )
    op.create_index("ix_impact_figures_pool", "impact_figures", ["pool_id", "field"], if_not_exists=True)
    op.execute(_ONLY_ADDED)
    op.execute("DROP TRIGGER IF EXISTS trg_impact_figures_only_added ON impact_figures")
    op.execute("CREATE TRIGGER trg_impact_figures_only_added BEFORE UPDATE OR DELETE ON impact_figures "
               "FOR EACH ROW EXECUTE FUNCTION arp_impact_figures_only_added()")


def _checks_table() -> None:
    op.create_table(
        "impact_figure_checks",
        sa.Column("check_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("ref", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("outcome", sa.Text, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("checked_by", sa.Text, nullable=False),
        _now("checked_at"),
        sa.ForeignKeyConstraint(["ref", "version"], ["impact_figures.ref", "impact_figures.version"], name="fk_impact_figure_checks_figure"),
        sa.CheckConstraint("outcome IN ('confirmed', 'looked_again')", name="ck_impact_figure_checks_outcome"),
        if_not_exists=True,
    )
    op.create_index("ix_impact_figure_checks_figure", "impact_figure_checks", ["ref", "version"], if_not_exists=True)


def _list_and_calculation_tables() -> None:
    op.create_table(
        "bond_lists",
        sa.Column("portfolio_id", sa.Text, sa.ForeignKey("portfolios.portfolio_id"), primary_key=True),
        sa.Column("as_of_date", sa.Text, primary_key=True),
        sa.Column("volume_eur", sa.Float, nullable=False),
        sa.Column("eur_per_unit", pg.JSONB, nullable=False),
        sa.Column("source", sa.Text),
        sa.Column("added_by", sa.Text, nullable=False),
        _now("added_at"),
        if_not_exists=True,
    )
    op.create_table(
        "impact_calculations",
        sa.Column("calculation_id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("portfolio_id", sa.Text, sa.ForeignKey("portfolios.portfolio_id"), nullable=False),
        sa.Column("as_of_date", sa.Text, nullable=False),
        sa.Column("inputs", pg.JSONB, nullable=False),
        sa.Column("result", pg.JSONB, nullable=False),
        sa.Column("saved_by", sa.Text, nullable=False),
        _now("saved_at"),
        if_not_exists=True,
    )
    op.create_index("ix_impact_calculations_list", "impact_calculations", ["portfolio_id", "as_of_date"], if_not_exists=True)


def upgrade() -> None:
    _bond_and_pool_tables()
    _figures_table()
    _checks_table()
    _list_and_calculation_tables()
    for table in _TABLES:
        op.execute(f"SELECT arp_journal_table('{table}')")


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table, if_exists=True)
    op.execute("DROP FUNCTION IF EXISTS arp_impact_figures_only_added()")
