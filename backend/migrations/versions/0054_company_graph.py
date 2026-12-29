"""Company graph: subsidiaries of registry companies, and the directors and officers their SEC filings name.

Four new tables (spec company-graph): `group_entities`, `people`, `person_roles` and `blocked_people`. No existing table changes.
Idempotent. Imports nothing from `arp`. The downgrade drops the four tables and their rows in the change journal, which name people.

Revision ID: 0054_company_graph
Revises: 0053_observation_calls
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0054_company_graph"
down_revision: str | Sequence[str] | None = "0053_observation_calls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("group_entities", "people", "person_roles", "blocked_people")


def _company_id() -> sa.Column:
    return sa.Column("company_id", pg.UUID(as_uuid=True), sa.ForeignKey("companies.id"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "group_entities",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        _company_id(),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("country", sa.Text, nullable=False, server_default=""),
        sa.Column("lei", sa.Text),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("source_doc", sa.Text, nullable=False),
        sa.Column("first_on", sa.Date, nullable=False),
        sa.Column("last_on", sa.Date, nullable=False),
        sa.CheckConstraint("source IN ('gleif', 'sec_filing')", name="ck_group_entities_source"),
        sa.UniqueConstraint("company_id", "source", "name", "country", name="uq_group_entities_entity"),
        if_not_exists=True,
    )
    op.create_table(
        "people",
        sa.Column("sec_number", sa.String(10), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        "person_roles",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("sec_number", sa.String(10), sa.ForeignKey("people.sec_number", ondelete="CASCADE"), nullable=False),
        _company_id(),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False, server_default=""),
        sa.Column("first_on", sa.Date, nullable=False),
        sa.Column("last_on", sa.Date, nullable=False),
        sa.Column("left_on", sa.Date),
        sa.Column("source_doc", sa.Text, nullable=False),
        sa.CheckConstraint("role IN ('director', 'officer')", name="ck_person_roles_role"),
        sa.UniqueConstraint("sec_number", "company_id", "role", "title", name="uq_person_roles_role"),
        if_not_exists=True,
    )
    op.create_index("ix_person_roles_company", "person_roles", ["company_id"], if_not_exists=True)
    op.create_table(
        "blocked_people",
        sa.Column("sec_number", sa.String(10), primary_key=True),
        sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        if_not_exists=True,
    )
    for table in _TABLES:
        op.execute(sa.text(f"SELECT arp_journal_table('{table}')"))
        op.execute(sa.text(f"SELECT arp_count_changes('{table}')"))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM change_journal WHERE table_name IN ('group_entities', 'people', 'person_roles', 'blocked_people')"))
    for table in ("person_roles", "people", "blocked_people", "group_entities"):
        op.drop_table(table, if_exists=True)
