"""Agent turn event log: ordered realtime events per turn and thread for SSE replay and worker-to-API push.

Spec: docs/superpowers/specs/2027-01-02-agent-os-hardening-and-coverage.md.
No stored row changes. Idempotent. Imports nothing from `arp`. The downgrade drops the table.

Revision ID: 0059_agent_turn_events
Revises: 0058_model_call_log
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0059_agent_turn_events"
down_revision: str | Sequence[str] | None = "0058_model_call_log"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_turn_events",
        sa.Column("event_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("thread_id", sa.Text, nullable=False),
        sa.Column("turn_id", sa.Text, nullable=False),
        sa.Column("asked_by", sa.Text, nullable=False),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("event_type", sa.Text, nullable=False),
        sa.Column("payload_json", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        if_not_exists=True,
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_turn_events_turn_seq ON agent_turn_events (turn_id, seq)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_agent_turn_events_user_event ON agent_turn_events (asked_by, event_id DESC)")
    op.execute("SELECT arp_journal_table('agent_turn_events')")
    op.execute("SELECT arp_count_changes('agent_turn_events')")


def downgrade() -> None:
    op.drop_table("agent_turn_events", if_exists=True)
