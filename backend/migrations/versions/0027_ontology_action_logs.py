"""Kinetic layer: immutable audit log `ontology_action_logs` for governed write-back `ActionReceipt`s.

Idempotent (also as offline SQL): uses `CREATE TABLE IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS`.
Imports nothing from `arp`.

Revision ID: 0027_ontology_action_logs
Revises: 0026_vote_override_direction
Create Date: 2026-12-16
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0027_ontology_action_logs"
down_revision: str | Sequence[str] | None = "0026_vote_override_direction"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ontology_action_logs (
            action_id TEXT PRIMARY KEY,
            action_kind TEXT NOT NULL,
            status TEXT NOT NULL,
            target_entity_kind TEXT NOT NULL,
            target_entity_id TEXT NOT NULL,
            company_id TEXT NULL,
            rationale TEXT NOT NULL,
            payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            evidence_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            skill_id TEXT NULL,
            exploration_id TEXT NULL,
            proposed_by TEXT NOT NULL,
            proposed_at TIMESTAMPTZ NOT NULL,
            decided_by TEXT NULL,
            decided_at TIMESTAMPTZ NULL,
            decision_note TEXT NULL,
            execution_result_json JSONB NULL,
            execution_error TEXT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ontology_action_logs_status_proposed "
        "ON ontology_action_logs (status, proposed_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ontology_action_logs_company "
        "ON ontology_action_logs (company_id) WHERE company_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_ontology_action_logs_company")
    op.execute("DROP INDEX IF EXISTS ix_ontology_action_logs_status_proposed")
    op.execute("DROP TABLE IF EXISTS ontology_action_logs")
