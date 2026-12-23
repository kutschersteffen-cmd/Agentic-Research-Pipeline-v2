"""argus-projects-extras slice 7: the column `projects.addons`, a project's add-on schemas.

Spec: docs/superpowers/specs/2026-12-22-argus-projects-extras.md. A list of `{"addon_id", "label", "schema_ref",
"source_schema_ref", "removed"}`. Idempotent: a column that exists is left alone. Imports nothing from `arp`. The downgrade
drops the column; the add-on list is lost, the registered schemas stay.

Revision ID: 0039_argus_project_addons
Revises: 0038_argus_projects
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0039_argus_project_addons"
down_revision: str | Sequence[str] | None = "0038_argus_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS addons jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN IF EXISTS addons")
