"""argus-project-screens slice 1: the column `projects.setup`, a project's company sources and its run and page settings.

Spec: docs/superpowers/specs/2026-12-23-argus-project-screens.md, decision 1. `{}` means nobody has written it: the project
then reads its stored `universe` as one list of single companies. Idempotent: a column that exists is left alone. Imports
nothing from `arp`. The downgrade drops the column; the sources are lost, `universe` with their companies stays.

Revision ID: 0046_argus_project_setup
Revises: 0045_observation_qualifiers
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0046_argus_project_setup"
down_revision: str | Sequence[str] | None = "0045_observation_qualifiers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS setup jsonb NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN IF EXISTS setup")
