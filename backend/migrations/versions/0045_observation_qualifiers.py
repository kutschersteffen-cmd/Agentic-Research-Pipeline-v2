"""page-reading-fact-vocabulary slice 3: a stored value keeps its qualifiers and the source of its exchange rate.

Spec: docs/superpowers/specs/2026-12-22-page-reading-fact-vocabulary.md. Two new columns of `field_observations`, no data is
changed: an existing row has no qualifiers, and a null `fx_rate_ref` beside an `fx_rate` means the Federal Reserve table,
the only one there was. Idempotent. Imports nothing from `arp`. The downgrade drops both columns with their values.

Revision ID: 0045_observation_qualifiers
Revises: 0044_drop_vds_tables
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0045_observation_qualifiers"
down_revision: str | Sequence[str] | None = "0044_drop_vds_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE field_observations ADD COLUMN IF NOT EXISTS qualifiers jsonb NOT NULL DEFAULT '[]'::jsonb")
    op.execute("ALTER TABLE field_observations ADD COLUMN IF NOT EXISTS fx_rate_ref text")


def downgrade() -> None:
    op.execute("ALTER TABLE field_observations DROP COLUMN IF EXISTS fx_rate_ref")
    op.execute("ALTER TABLE field_observations DROP COLUMN IF EXISTS qualifiers")
