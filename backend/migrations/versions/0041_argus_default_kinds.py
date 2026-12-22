"""argus-annual-report: ESG and Green Bonds ask for annual and sustainability reports by default.

Spec: docs/superpowers/specs/2026-12-22-argus-annual-report.md. Sets `projects.document_kinds` on the two rows only while
the list is empty and no person has edited the project (`updated_by IS NULL`), so a choice already made stays. Idempotent.
Imports nothing from `arp`. The downgrade empties the lists again under the same condition.

Revision ID: 0041_argus_default_kinds
Revises: 0040_vote_meeting_country
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0041_argus_default_kinds"
down_revision: str | Sequence[str] | None = "0040_vote_meeting_country"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS = '["annual_report", "sustainability_report"]'
_ROWS = "project_id IN ('esg', 'green-bonds') AND updated_by IS NULL"


def upgrade() -> None:
    op.execute(f"UPDATE projects SET document_kinds = '{_KINDS}'::jsonb WHERE {_ROWS} AND document_kinds = '[]'::jsonb")


def downgrade() -> None:
    op.execute(f"UPDATE projects SET document_kinds = '[]'::jsonb WHERE {_ROWS} AND document_kinds = '{_KINDS}'::jsonb")
