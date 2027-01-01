"""model-call-log: `model_calls` also holds the calls outside Argus runs, and a job knows who asked for it.

Spec: docs/superpowers/specs/2027-01-01-model-call-log.md. Stored rows are unchanged; the new columns are null on them.
Idempotent. Imports nothing from `arp`. The downgrade deletes the calls outside runs, which the old table cannot hold.

Revision ID: 0058_model_call_log
Revises: 0057_company_logos
Create Date: 2027-01-01
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0058_model_call_log"
down_revision: str | Sequence[str] | None = "0057_company_logos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RUN_COLUMNS = ("run_id", "attempt_no", "company_key", "stage", "role")


def upgrade() -> None:
    op.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS asked_by TEXT")
    op.execute("ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS step TEXT, ADD COLUMN IF NOT EXISTS job_id BIGINT, "
               "ADD COLUMN IF NOT EXISTS asked_by TEXT")
    op.execute("ALTER TABLE model_calls " + ", ".join(f"ALTER COLUMN {c} DROP NOT NULL" for c in _RUN_COLUMNS))
    op.execute("ALTER TABLE model_calls DROP CONSTRAINT IF EXISTS ck_model_calls_run")
    op.execute("ALTER TABLE model_calls ADD CONSTRAINT ck_model_calls_run "
               f"CHECK (num_nulls({', '.join(_RUN_COLUMNS)}) IN (0, 5))")


def downgrade() -> None:
    op.execute("DELETE FROM model_calls WHERE run_id IS NULL")
    op.execute("ALTER TABLE model_calls DROP CONSTRAINT IF EXISTS ck_model_calls_run")
    op.execute("ALTER TABLE model_calls " + ", ".join(f"ALTER COLUMN {c} SET NOT NULL" for c in _RUN_COLUMNS))
    op.execute("ALTER TABLE model_calls DROP COLUMN IF EXISTS step, DROP COLUMN IF EXISTS job_id, DROP COLUMN IF EXISTS asked_by")
    op.execute("ALTER TABLE jobs DROP COLUMN IF EXISTS asked_by")
