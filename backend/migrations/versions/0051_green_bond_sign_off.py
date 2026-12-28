"""Green Bonds: kind and date of each document, who confirmed a report for a bond, who released a result, found reports.

Two new tables. `impact_pool_bonds` and `impact_calculations` get two empty columns each; no stored row changes.
Idempotent. Imports nothing from `arp`. The downgrade drops the tables and the columns.

Revision ID: 0051_green_bond_sign_off
Revises: 0050_green_bond_impact
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0051_green_bond_sign_off"
down_revision: str | Sequence[str] | None = "0050_green_bond_impact"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("impact_documents", "impact_report_finds")
_SIGNED = (("impact_pool_bonds", "confirmed"), ("impact_calculations", "released"))


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "impact_documents",
        sa.Column("document", sa.Text, primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("dated", sa.Text, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("added_by", sa.Text, nullable=False),
        _now("added_at"),
        sa.CheckConstraint("kind IN ('report', 'framework', 'review', 'annual_report', 'other')", name="ck_impact_documents_kind"),
        sa.CheckConstraint(r"dated ~ '^\d{4}-\d{2}(-\d{2})?$'", name="ck_impact_documents_dated"),
        if_not_exists=True,
    )
    op.create_table(
        "impact_report_finds",
        sa.Column("find_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("company_id", pg.UUID(as_uuid=True), sa.ForeignKey("companies.id", name="fk_impact_report_finds_company_id"), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False, server_default=sa.text("'new'")),
        _now("found_at"),
        sa.Column("decided_by", sa.Text),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("company_id", "url", name="uq_impact_report_finds_company_url"),
        sa.CheckConstraint("state IN ('new', 'useful', 'dismissed')", name="ck_impact_report_finds_state"),
        if_not_exists=True,
    )
    for table, word in _SIGNED:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {word}_by TEXT")
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {word}_at TIMESTAMPTZ")
    for table in _TABLES:
        op.execute(f"SELECT arp_journal_table('{table}')")


def downgrade() -> None:
    for table, word in _SIGNED:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {word}_by, DROP COLUMN IF EXISTS {word}_at")
    for table in reversed(_TABLES):
        op.drop_table(table, if_exists=True)
