"""job-engine-completion slice 1: at most one active `plan_run` job per plan.

Spec: docs/superpowers/specs/2026-12-20-job-engine-completion.md. Idempotent: an index that exists is left alone.
Plans are not rows of `runs`, so `uq_jobs_active_run` (which needs a `run_id`) does not cover them.

Revision ID: 0030_plan_run_unique
Revises: 0028_vds_voting_analytics
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_plan_run_unique"
down_revision: str | Sequence[str] | None = "0028_vds_voting_analytics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("uq_jobs_active_plan", "jobs", [sa.text("(params->>'plan_id')")], unique=True,
                    postgresql_where=sa.text("kind = 'plan_run' AND status IN ('queued', 'running')"), if_not_exists=True)


def downgrade() -> None:
    op.drop_index("uq_jobs_active_plan", table_name="jobs", if_exists=True)
