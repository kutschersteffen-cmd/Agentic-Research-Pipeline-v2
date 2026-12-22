"""one-voting-store slice 1: `vote_meetings.country`, the issuer's country (ISO code) that ISS VDS files carry.

Spec: docs/superpowers/specs/2026-12-22-one-voting-store.md. One nullable text column, no data is changed. Idempotent: a
column that exists is left alone. Imports nothing from `arp`. The downgrade drops the column; its values are lost.

Revision ID: 0040_vote_meeting_country
Revises: 0039_argus_project_addons
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0040_vote_meeting_country"
down_revision: str | Sequence[str] | None = "0039_argus_project_addons"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE vote_meetings ADD COLUMN IF NOT EXISTS country text")


def downgrade() -> None:
    op.execute("ALTER TABLE vote_meetings DROP COLUMN IF EXISTS country")
