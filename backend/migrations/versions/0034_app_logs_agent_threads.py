"""run-inputs-in-postgres slice 3: append-only logs as rows, Ask threads as two tables.

Spec: docs/superpowers/specs/2026-12-20-run-inputs-in-postgres.md. `app_log_rows` takes the events of five logs that
were one growing `app_documents` document each; `agent_threads` and `agent_turns` take the Ask threads. The existing
rows are copied in order and their source rows deleted in the same transaction; the downgrade writes them back (the new
`stewardship_selection` log came from files and is not written back). Idempotent: a table or index that exists is left
alone, and a copy only finds what is still in `app_documents`. Imports nothing from `arp`.

Revision ID: 0034_app_logs_agent_threads
Revises: 0033_stw_policy_versions
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0034_app_logs_agent_threads"
down_revision: str | Sequence[str] | None = "0033_stw_policy_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# log name == app_documents namespace; (doc_key, key of the list inside the payload)
LOGS = {
    "stewardship_triggers": ("events", "rows"),
    "stewardship_notes": ("all", "notes"),
    "stewardship_programmes": ("events", "events"),
    "identifier_map": ("rows", "rows"),
    "topic_candidates": ("all", "candidates"),
}
AGENT = ("agent_thread", "agent_turn")


def upgrade() -> None:
    op.create_table(
        "app_log_rows",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("log", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False, server_default=""),
        sa.Column("body", JSONB(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True)
    op.create_index("ix_app_log_rows_log_scope_id", "app_log_rows", ["log", "scope", "id"], if_not_exists=True)
    op.create_table(
        "agent_threads",
        sa.Column("thread_id", sa.Text(), nullable=False),
        sa.Column("asked_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("thread_id"),
        if_not_exists=True)
    op.create_index("ix_agent_threads_asked_by_updated_at", "agent_threads", ["asked_by", sa.text("updated_at DESC")], if_not_exists=True)
    op.create_table(
        "agent_turns",
        sa.Column("turn_id", sa.Text(), nullable=False),
        sa.Column("thread_id", sa.Text(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("asked_by", sa.Text(), nullable=False),
        sa.Column("body", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("turn_id"),
        sa.ForeignKeyConstraint(["thread_id"], ["agent_threads.thread_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("thread_id", "seq", name="uq_agent_turns_thread_id_seq"),
        if_not_exists=True)
    bind = op.get_bind()
    for log, (doc_key, list_key) in LOGS.items():
        bind.execute(sa.text(
            "INSERT INTO app_log_rows (log, scope, body) "
            "SELECT :log, '', e.value FROM app_documents d "
            "CROSS JOIN LATERAL jsonb_array_elements(d.payload -> CAST(:list_key AS text)) WITH ORDINALITY AS e(value, ord) "
            "WHERE d.namespace = :log AND d.doc_key = :doc_key ORDER BY e.ord"), {"log": log, "doc_key": doc_key, "list_key": list_key})
    bind.execute(sa.text(
        "INSERT INTO agent_threads (thread_id, asked_by, created_at, updated_at) "
        "SELECT doc_key, payload ->> 'asked_by', created_at, updated_at FROM app_documents "
        "WHERE namespace = 'agent_thread' ON CONFLICT (thread_id) DO NOTHING"))
    bind.execute(sa.text(
        "INSERT INTO agent_turns (turn_id, thread_id, seq, asked_by, body, created_at) "
        "SELECT x.turn_id, x.thread_id, x.seq, x.asked_by, x.body, x.created_at FROM ("
        "  SELECT t.doc_key AS turn_id, d.doc_key AS thread_id, "
        "         row_number() OVER (PARTITION BY d.doc_key ORDER BY e.ord) - 1 AS seq, "
        "         t.payload ->> 'asked_by' AS asked_by, t.payload AS body, "
        "         coalesce((t.payload ->> 'created_at')::timestamptz, t.created_at) AS created_at "
        "  FROM app_documents d "
        "  CROSS JOIN LATERAL jsonb_array_elements_text(d.payload -> 'turn_ids') WITH ORDINALITY AS e(turn_id, ord) "
        "  JOIN app_documents t ON t.namespace = 'agent_turn' AND t.doc_key = e.turn_id "
        "  WHERE d.namespace = 'agent_thread') x ON CONFLICT (turn_id) DO NOTHING"))
    bind.execute(sa.text(
        "UPDATE agent_threads t SET created_at = s.first_at, updated_at = s.last_at "
        "FROM (SELECT thread_id, min(created_at) AS first_at, max(created_at) AS last_at FROM agent_turns GROUP BY thread_id) s "
        "WHERE t.thread_id = s.thread_id"))
    bind.execute(sa.text("DELETE FROM app_documents WHERE namespace = ANY(:namespaces)"), {"namespaces": [*LOGS, *AGENT]})


def downgrade() -> None:
    bind = op.get_bind()
    for log, (doc_key, list_key) in LOGS.items():
        bind.execute(sa.text(
            "INSERT INTO app_documents (namespace, doc_key, payload, version, created_at, updated_at) "
            "SELECT :log, :doc_key, jsonb_build_object(CAST(:list_key AS text), jsonb_agg(body ORDER BY id)), 1, now(), now() "
            "FROM app_log_rows WHERE log = :log AND scope = '' HAVING count(*) > 0 "
            "ON CONFLICT (namespace, doc_key) DO UPDATE SET payload = EXCLUDED.payload, updated_at = now()"),
            {"log": log, "doc_key": doc_key, "list_key": list_key})
    bind.execute(sa.text(
        "INSERT INTO app_documents (namespace, doc_key, payload, version, created_at, updated_at) "
        "SELECT 'agent_turn', turn_id, body, 1, created_at, created_at FROM agent_turns "
        "ON CONFLICT (namespace, doc_key) DO UPDATE SET payload = EXCLUDED.payload"))
    bind.execute(sa.text(
        "INSERT INTO app_documents (namespace, doc_key, payload, version, created_at, updated_at) "
        "SELECT 'agent_thread', t.thread_id, jsonb_build_object('asked_by', t.asked_by, "
        "  'turn_ids', coalesce((SELECT jsonb_agg(x.turn_id ORDER BY x.seq) FROM agent_turns x WHERE x.thread_id = t.thread_id), '[]'::jsonb)), "
        "1, t.created_at, t.updated_at FROM agent_threads t "
        "ON CONFLICT (namespace, doc_key) DO UPDATE SET payload = EXCLUDED.payload"))
    op.drop_table("agent_turns")
    op.drop_table("agent_threads")
    op.drop_table("app_log_rows")
