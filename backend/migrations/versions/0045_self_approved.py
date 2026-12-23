"""Development mode: one person may approve their own work, also where the database guards the second person.

Four tables refuse an approval by the author with a CHECK constraint. Each gets `self_approved` (default false), and its
constraint now also passes when that column is true. The app sets it only for the dev sign-in without a token, so an
approval by the author stays refused for signed-in users and is visible in the row where it was allowed. No stored row
changes: the constraints are added NOT VALID, so they bind new and changed rows and do not re-read old ones (0004 did
the same for `stw_activities`). Idempotent. Imports nothing from `arp`.
The downgrade drops the columns and puts the old constraints back; rows somebody approved alone stay.

Revision ID: 0045_self_approved
Revises: 0044_drop_vds_tables
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0045_self_approved"
down_revision: str | Sequence[str] | None = "0044_drop_vds_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WS_CHARS = r"E' \t\n\r\f\x0b\u00a0'"


def _bt(col: str) -> str:
    return f"btrim({col}, {_WS_CHARS})"


def _differs(a: str, b: str) -> str:
    return f"lower({_bt(a)}) <> lower({_bt(b)})"


# (table, constraint, its rule as revisions 0004, 0020 and 0024 created it)
_RULES = (
    ("stw_evidence_assessments", "ck_stw_evidence_four_eyes",
     f"validator_name IS NULL OR (length({_bt('validator_name')}) > 0 AND {_differs('validator_name', 'assessed_by')})"),
    ("stw_activities", "ck_stw_activities_e6_four_eyes",
     "e6_interaction_type <> 'advocacy_pressure' OR approved_by IS NULL OR logged_by IS NULL "
     f"OR {_differs('approved_by', 'logged_by')}"),
    ("theme_node_codes", "ck_theme_node_codes_four_eyes",
     "status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_by <> proposed_by)"),
    ("driver_links", "ck_driver_links_four_eyes",
     "status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_by <> proposed_by)"),
)


def _replace(table: str, name: str, rule: str) -> None:
    op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
    op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({rule}) NOT VALID")


def upgrade() -> None:
    for table, name, rule in _RULES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS self_approved boolean NOT NULL DEFAULT false")
        _replace(table, name, f"self_approved OR {rule}")


def downgrade() -> None:
    for table, name, rule in _RULES:
        _replace(table, name, rule)
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS self_approved")
