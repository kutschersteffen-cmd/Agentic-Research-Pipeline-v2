"""stewardiq-voting-studio: DWS ISS VDS tables (vds_funds, vds_meetings, vds_meeting_funds, vds_ballot_items)
and purge of non-VDS legacy vote rows.

Spec: docs/superpowers/specs/2026-12-19-stewardiq-voting-studio.md. Idempotent (`if_not_exists=True`).
Imports nothing from `arp`.

Revision ID: 0028_vds_voting_analytics
Revises: 0027_ontology_action_logs
Create Date: 2026-12-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_vds_voting_analytics"
down_revision: str | Sequence[str] | None = "0027_ontology_action_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vds_funds",
        sa.Column("fund_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("fund_name", sa.Text(), nullable=False),
        sa.Column("fund_family_id", sa.Integer(), nullable=True),
        sa.Column("fund_family_name", sa.Text(), nullable=True),
        sa.Column("customer_id", sa.Integer(), nullable=False, server_default="4585"),
        sa.PrimaryKeyConstraint("fund_id"),
        if_not_exists=True,
    )

    op.create_table(
        "vds_meetings",
        sa.Column("meeting_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("company_name", sa.Text(), nullable=False),
        sa.Column("ticker", sa.Text(), nullable=True),
        sa.Column("security_id", sa.Text(), nullable=True),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("sector", sa.Text(), nullable=True),
        sa.Column("meeting_date", sa.Date(), nullable=True),
        sa.Column("record_date", sa.Date(), nullable=True),
        sa.Column("meeting_type", sa.Text(), nullable=True),
        sa.Column("voting_policy", sa.Text(), nullable=True),
        sa.Column("fund_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("customer_id", sa.Integer(), nullable=False, server_default="4585"),
        sa.PrimaryKeyConstraint("meeting_id"),
        if_not_exists=True,
    )
    op.create_index("ix_vds_meetings_year", "vds_meetings", ["year"], if_not_exists=True)
    op.create_index("ix_vds_meetings_country", "vds_meetings", ["country"], if_not_exists=True)
    op.create_index("ix_vds_meetings_date", "vds_meetings", ["meeting_date"], if_not_exists=True)
    op.create_index("ix_vds_meetings_type", "vds_meetings", ["meeting_type"], if_not_exists=True)

    op.create_table(
        "vds_meeting_funds",
        sa.Column("meeting_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("fund_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("meeting_id", "fund_id"),
        if_not_exists=True,
    )
    op.create_index("ix_vds_meeting_funds_fund_id", "vds_meeting_funds", ["fund_id"], if_not_exists=True)

    op.create_table(
        "vds_ballot_items",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("meeting_id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("item_number", sa.Text(), nullable=True),
        sa.Column("proposal_text", sa.Text(), nullable=False),
        sa.Column("mgmt_rec", sa.Text(), nullable=True),
        sa.Column("dws_vote", sa.Text(), nullable=True),
        sa.Column("voted_against_mgmt", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("esg_pillar", sa.Text(), nullable=False, server_default="G"),
        sa.Column("sponsor", sa.Text(), nullable=False, server_default="Management"),
        sa.Column("proposal_category", sa.Text(), nullable=False, server_default="Other / Routine"),
        sa.Column("policy_clause", sa.Text(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_vds_ballot_items_meeting_id", "vds_ballot_items", ["meeting_id"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_year", "vds_ballot_items", ["year"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_vote", "vds_ballot_items", ["dws_vote"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_clause", "vds_ballot_items", ["policy_clause"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_against", "vds_ballot_items", ["voted_against_mgmt"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_esg", "vds_ballot_items", ["esg_pillar"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_sponsor", "vds_ballot_items", ["sponsor"], if_not_exists=True)
    op.create_index("ix_vds_ballot_items_category", "vds_ballot_items", ["proposal_category"], if_not_exists=True)


def downgrade() -> None:
    op.drop_table("vds_ballot_items")
    op.drop_table("vds_meeting_funds")
    op.drop_table("vds_meetings")
    op.drop_table("vds_funds")
