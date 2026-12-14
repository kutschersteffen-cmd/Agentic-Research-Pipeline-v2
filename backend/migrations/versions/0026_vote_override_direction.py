"""stewardiq-stewardos slice 5: client exceptions of type `voting_override` carry a `vote_direction`.

Spec: docs/superpowers/specs/2026-12-12-stewardiq-stewardos.md, slice 5. Idempotent (also as offline SQL): the column is
added if missing, the type CHECK is dropped if it exists and created again with `voting_override`. Imports nothing from `arp`.

Revision ID: 0026_vote_override_direction
Revises: 0025_run_artifacts
Create Date: 2026-12-14
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0026_vote_override_direction"
down_revision: str | Sequence[str] | None = "0025_run_artifacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPES = "'exclusion_list', 'programme_override', 'threshold_override', 'reporting_overlay'"


def _type_check(types: str, *, not_valid: bool = False) -> None:
    op.execute("ALTER TABLE stw_client_exceptions DROP CONSTRAINT IF EXISTS ck_stw_client_exceptions_type")
    op.execute(
        f"ALTER TABLE stw_client_exceptions ADD CONSTRAINT ck_stw_client_exceptions_type CHECK (exception_type IN ({types}))"
        + (" NOT VALID" if not_valid else "")
    )


def upgrade() -> None:
    op.execute("ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS vote_direction TEXT")
    _type_check(f"{_TYPES}, 'voting_override'")


def downgrade() -> None:
    _type_check(_TYPES, not_valid=True)  # voting rules that exist stay and are not re-checked
    op.execute("ALTER TABLE stw_client_exceptions DROP COLUMN IF EXISTS vote_direction")
