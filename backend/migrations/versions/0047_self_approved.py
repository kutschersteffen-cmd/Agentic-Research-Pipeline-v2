"""Development mode: one person may approve their own work, also where the database guards the second person.

Four tables refuse an approval by the author with a CHECK constraint. Each gets `self_approved` (default false), and its
constraint now also passes when that column is true. The app sets it only for the dev sign-in without a token, so an
approval by the author stays refused for signed-in users and is visible in the row where it was allowed.
The two VOICE report views of revision 0004 hold back an assessment its author validated; they now release one with the mark.
An existing row that breaks its rule gets the mark: none on a first upgrade, the ones approved alone after a downgrade.
Idempotent. Imports nothing from `arp`.
The downgrade puts the old constraints (NOT VALID) and views back and drops the columns. Rows somebody approved alone
stay, but cannot be edited until the next upgrade marks them again.

Revision ID: 0047_self_approved
Revises: 0046_argus_project_setup
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence
from types import ModuleType

import sqlalchemy as sa
from alembic import op

revision: str = "0047_self_approved"
down_revision: str | Sequence[str] | None = "0046_argus_project_setup"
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


def _voice_revision() -> ModuleType:
    """Revision 0004, which holds the SQL of the two report views."""
    context = op.get_context().environment_context
    assert context is not None
    return context.script.get_revision("0004_stewardiq_voice").module


def _voice_views(voice: ModuleType) -> tuple[str, str]:
    return voice.VIEW_VOICE_LAYER_A_EXTERNAL_SQL, voice.VIEW_VOICE_LAYER_A_INTERNAL_AUDIT_SQL


def current_voice_views() -> list[str]:
    """The views as this revision leaves them; revision 0049 builds on them."""
    voice = _voice_revision()
    same_person = f"lower({voice._bt('e.validator_name')}) = lower({voice._bt('e.assessed_by')})"
    views = _voice_views(voice)
    assert all(same_person in view for view in views)
    return [view.replace(same_person, f"(NOT e.self_approved AND {same_person})") for view in views]


def upgrade() -> None:
    for table, name, rule in _RULES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS self_approved boolean NOT NULL DEFAULT false")
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(f"UPDATE {table} SET self_approved = true WHERE NOT self_approved AND NOT ({rule})")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK (self_approved OR {rule})")
    for view in current_voice_views():
        op.execute(sa.text(view))


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_voice_layer_a_external, v_voice_layer_a_internal_audit")  # they read the column
    for table, name, rule in _RULES:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({rule}) NOT VALID")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS self_approved")
    for view in _voice_views(_voice_revision()):
        op.execute(sa.text(view))
