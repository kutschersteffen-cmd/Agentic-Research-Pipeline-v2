"""one-voting-store slice 1: `vote_meetings.country`, the issuer's country (ISO code) that ISS VDS files carry.

Spec: docs/superpowers/specs/2026-12-22-one-voting-store.md. One nullable text column, no data is changed. Idempotent: a
column that exists is left alone. Imports nothing from `arp`. The downgrade drops the column; its values are lost.

Revision ID: 0039_vote_meeting_country
Revises: 0038_argus_projects
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039_vote_meeting_country"
down_revision: str | Sequence[str] | None = "0038_argus_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column() -> bool:
    return "country" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("vote_meetings")}


def upgrade() -> None:
    if not _has_column():
        op.add_column("vote_meetings", sa.Column("country", sa.Text(), nullable=True))


def downgrade() -> None:
    if _has_column():
        op.drop_column("vote_meetings", "country")
