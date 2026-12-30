"""Company logos: the table `company_logos`, one small picture per company, filled by `arp db logos load`.

The change journal leaves the table out: `arp db logos load` fills it again at any time, a load must not stop the undo of a
merge, and the journal travels in a demo package, which is public and holds no logos.

No stored row changes. Idempotent. Imports nothing from `arp`. The downgrade drops the table.

Revision ID: 0057_company_logos
Revises: 0056_one_company_id
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057_company_logos"
down_revision: str | Sequence[str] | None = "0056_one_company_id"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_logos",
        sa.Column("company_id", sa.Uuid, sa.ForeignKey("companies.id", name="fk_company_logos_company_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("image", sa.LargeBinary, nullable=False),
        sa.Column("wide", sa.Boolean, nullable=False),
        sa.Column("source_url", sa.Text, nullable=False),
        sa.Column("fetched_on", sa.Date, nullable=False),
        if_not_exists=True,
    )
    op.execute("SELECT arp_count_changes('company_logos')")


def downgrade() -> None:
    op.drop_table("company_logos", if_exists=True)
