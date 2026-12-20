"""run-inputs-in-postgres slice 1: a run's inputs (`run_inputs`) and the `screening` stream of `run_log`.

Spec: docs/superpowers/specs/2026-12-20-run-inputs-in-postgres.md. Idempotent (a table or index that exists is left
alone, the stream constraint is dropped and re-made). Imports nothing from `arp`.

Revision ID: 0031_run_inputs
Revises: 0028_vds_voting_analytics
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0031_run_inputs"
down_revision: str | Sequence[str] | None = "0028_vds_voting_analytics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAMES = ("schema", "theme", "step_settings", "start_request", "inputs", "routing", "field_requests", "argus_review", "only_documents")
_STREAMS = ("events", "live_log", "restatements")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _stream_check(streams: tuple[str, ...]) -> None:
    op.execute("ALTER TABLE run_log DROP CONSTRAINT IF EXISTS ck_run_log_stream")
    op.create_check_constraint("ck_run_log_stream", "run_log", _in("stream", streams))


def upgrade() -> None:
    op.create_table(
        "run_inputs",
        sa.Column("run_id", sa.Text(), sa.ForeignKey("runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("body", JSONB(), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("run_id", "name"),
        sa.CheckConstraint(_in("name", _NAMES), name="ck_run_inputs_name"),
        if_not_exists=True)
    _stream_check(_STREAMS + ("screening",))


def downgrade() -> None:
    op.execute("DELETE FROM run_log WHERE stream = 'screening'")
    _stream_check(_STREAMS)
    op.drop_table("run_inputs")
