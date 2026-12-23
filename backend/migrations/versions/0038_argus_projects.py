"""argus-projects slice 1: the table `projects` and its four rows (Proxy USA, ESG, Green Bonds, Themes).

Spec: docs/superpowers/specs/2026-12-21-argus-projects.md. Idempotent: a table that exists is left alone, and a row that
exists is not touched (`ON CONFLICT DO NOTHING`). Imports nothing from `arp`. The downgrade drops the table; the data is lost.

Revision ID: 0038_argus_projects
Revises: 0037_fk_indexes
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0038_argus_projects"
down_revision: str | Sequence[str] | None = "0037_fk_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PROJECTS = (("proxy-usa", "Proxy USA"), ("esg", "ESG"), ("green-bonds", "Green Bonds"), ("themes", "Themes"))


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("project_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("universe", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("document_kinds", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("settings", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("schema_ref", JSONB(), nullable=True),
        sa.Column("source_schema_ref", JSONB(), nullable=True),
        sa.Column(
            "review", JSONB(), nullable=False,
            server_default=sa.text("""'{"sample_pct": 0, "always_review_fields": []}'::jsonb"""),
        ),
        sa.Column("rev", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("project_id"),
        if_not_exists=True)
    for project_id, name in _PROJECTS:
        op.execute(
            sa.text("INSERT INTO projects (project_id, name) VALUES (:project_id, :name) ON CONFLICT (project_id) DO NOTHING")
            .bindparams(project_id=project_id, name=name))


def downgrade() -> None:
    op.drop_table("projects")
