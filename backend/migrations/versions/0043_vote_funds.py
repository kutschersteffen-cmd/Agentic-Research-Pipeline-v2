"""voting-dashboards slice B: `vote_funds` and `vote_meeting_funds`, the funds of the ISS VDS files and the meetings they held.

Spec: docs/superpowers/specs/2026-12-22-voting-dashboards.md. Two new tables, no data is changed. Idempotent: a table or
index that exists is left alone. Imports nothing from `arp`. The downgrade drops both tables; their rows are lost and
`scripts/ingest_vds.py` loads them again.

Revision ID: 0043_vote_funds
Revises: 0042_one_verdict_guard
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0043_vote_funds"
down_revision: str | Sequence[str] | None = "0042_one_verdict_guard"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS vote_funds (
            fund_id text PRIMARY KEY,
            source text NOT NULL,
            name text NOT NULL,
            family_id integer,
            family_name text
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS vote_meeting_funds (
            meeting_id text NOT NULL REFERENCES vote_meetings (meeting_id),
            fund_id text NOT NULL REFERENCES vote_funds (fund_id),
            PRIMARY KEY (meeting_id, fund_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_vote_meeting_funds_fund_id ON vote_meeting_funds (fund_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS vote_meeting_funds")
    op.execute("DROP TABLE IF EXISTS vote_funds")
