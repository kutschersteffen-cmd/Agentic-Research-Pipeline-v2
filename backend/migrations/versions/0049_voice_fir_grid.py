"""The two VOICE report views follow the grid of the FIR method (spec voice-influence, decision 18).

Until now level 1 read `Signal`, level 3 with a transparency goal `Contributory`, and level 4 of an active supporter
`Transformation`. The class now is that of page 32 of the method. A closed goal without a stored status now reads by its
result; before it always read as achieved. Columns, gates, role caps and stored levels stay as they are.
No table changes. Idempotent. Imports nothing from `arp`. The downgrade puts the views of revision 0047 back.

Revision ID: 0049_voice_fir_grid
Revises: 0048_change_journal
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0049_voice_fir_grid"
down_revision: str | Sequence[str] | None = "0048_change_journal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPE = "COALESCE(o.ambition_level, INITCAP(o.objective_type))"
_FULL_CLASS = f"{_TYPE} IN ('Strategic', 'Operational')"

# (text in the views of revision 0004, text from now on)
_CHANGES = (
    ("            WHEN 'closed'      THEN 'Closed - Achieved'\n",
     """            WHEN 'closed'      THEN CASE o.result
                WHEN 'partially_achieved' THEN 'Closed - Partially Achieved'
                WHEN 'not_achieved'       THEN 'Closed - Unachieved'
                ELSE 'Closed - Achieved'
            END
"""),
    (f"""        WHEN e.influence_level >= 4 AND {_FULL_CLASS} THEN 'Transformation'
        WHEN e.influence_level >= 3 THEN 'Contributory'
        ELSE 'Signal'
""",
     f"""        WHEN e.influence_level <= 1 THEN 'N/A (No influence)'
        WHEN e.influence_level = 2 OR c.coalition_role = 'Passive Signatory' THEN 'Signal'
        WHEN e.influence_level = 3 AND {_TYPE} = 'Transparency' THEN 'Signal'
        WHEN e.influence_level >= 4 AND {_FULL_CLASS} AND c.coalition_role IS DISTINCT FROM 'Active Participant' THEN 'Transformation'
        ELSE 'Contributory'
"""),
    (f"""        WHEN e.influence_level >= 4 AND {_FULL_CLASS} THEN 'voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation'
        WHEN e.influence_level >= 3 THEN 'voice_eligible=TRUE & validated L3 -> Contributory'
        ELSE 'voice_eligible=TRUE & L1-L2 -> Signal'
""",
     f"""        WHEN e.influence_level <= 1 THEN 'voice_eligible=TRUE & L1 -> N/A (No influence)'
        WHEN e.influence_level = 2 THEN 'voice_eligible=TRUE & L2 -> Signal'
        WHEN c.coalition_role = 'Passive Signatory' THEN 'voice_eligible=TRUE & passive support -> Signal'
        WHEN e.influence_level = 3 AND {_TYPE} = 'Transparency' THEN 'voice_eligible=TRUE & validated L3 & Transparency -> Signal'
        WHEN e.influence_level = 3 THEN 'voice_eligible=TRUE & validated L3 & no Transparency goal -> Contributory'
        WHEN c.coalition_role = 'Active Participant' THEN 'voice_eligible=TRUE & validated L4+ & active support -> Contributory'
        WHEN {_FULL_CLASS} THEN 'voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation'
        ELSE 'voice_eligible=TRUE & validated L4+ & Transparency or no goal type -> Contributory'
"""),
)


def _views_of_0047() -> list[str]:
    context = op.get_context().environment_context
    assert context is not None
    return context.script.get_revision("0047_self_approved").module.current_voice_views()


def upgrade() -> None:
    for view in _views_of_0047():
        for old, new in _CHANGES:
            assert view.count(old) == 1
            view = view.replace(old, new)
        op.execute(sa.text(view))


def downgrade() -> None:
    for view in _views_of_0047():
        op.execute(sa.text(view))
