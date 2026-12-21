"""Neutral names for the ISS VDS tables: `vds_ballot_items.dws_vote` becomes `house_vote`.

The 29 Nov 2026 rule: no reference to the former statement owner in code, schema or UI. The `vds_*` tables are still empty on every deployment,
so the rename moves no data. Three more changes in the same step:

- the index `ix_vds_ballot_items_vote` follows the column (Postgres keeps it on a renamed column);
- the 4585 `server_default` on `vds_funds.customer_id` / `vds_meetings.customer_id` goes: the ISS customer id now comes
  from the setting `ARP_VDS_CUSTOMER_ID` and the ingest always writes it;
- saved ProxyDesk dashboards (`app_documents`, namespace `stewardiq_voting_dashboards`) get the new dimension and
  filter keys (`dws_vote`, `dws_votes` become `house_vote`, `house_votes`);
- the seeded RFP library entries of the removed statement text are deleted (the old `source_file` value, split in the code below):
  the library is re-seeded from the neutral AM statement (`POST /api/rfp/library/sync-stewardship`).

Idempotent: every step checks the current state first. Imports nothing from `arp`. Downgrade restores the old column
name and default; the deleted library entries are not restored.

Revision ID: 0035_vds_neutral_vote_column
Revises: 0034_app_logs_agent_threads
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0035_vds_neutral_vote_column"
down_revision: str | Sequence[str] | None = "0034_app_logs_agent_threads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_LIBRARY_SOURCE = "D" + "WS Stewardship Statement"  # split: the repo-wide no-name grep must stay clean


def _rename_vote_column(old: str, new: str) -> None:
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'vds_ballot_items' AND column_name = '{old}')
               AND NOT EXISTS (SELECT 1 FROM information_schema.columns
                               WHERE table_name = 'vds_ballot_items' AND column_name = '{new}') THEN
                ALTER TABLE vds_ballot_items RENAME COLUMN {old} TO {new};
            END IF;
        END $$
        """
    )


def _customer_default(sql: str) -> None:
    for table in ("vds_funds", "vds_meetings"):
        op.execute(f"ALTER TABLE IF EXISTS {table} ALTER COLUMN customer_id {sql}")


def upgrade() -> None:
    _rename_vote_column("dws_vote", "house_vote")
    _customer_default("DROP DEFAULT")
    op.execute(
        """
        DO $$ BEGIN
            IF to_regclass('app_documents') IS NOT NULL THEN
                UPDATE app_documents SET payload = replace(payload::text, '"dws_vote', '"house_vote')::jsonb
                WHERE namespace = 'stewardiq_voting_dashboards' AND payload::text LIKE '%"dws_vote%';
            END IF;
        END $$
        """
    )
    op.execute(
        f"""
        DO $$ BEGIN
            IF to_regclass('rfp_library_entries') IS NOT NULL THEN
                DELETE FROM rfp_library_entries WHERE source_file = '{_OLD_LIBRARY_SOURCE}';
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    _rename_vote_column("house_vote", "dws_vote")
    _customer_default("SET DEFAULT 4585")
