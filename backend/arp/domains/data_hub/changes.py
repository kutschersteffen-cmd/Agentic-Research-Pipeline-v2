"""Merging two companies as a recorded change, and taking a change back (spec data-hub, slice 1)."""

from __future__ import annotations

from collections import Counter
from uuid import UUID

from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.db.change_journal import RELEASE, recording, undo
from arp.db.companies import merge
from arp.db.company_merge import refuse_unless_mergeable
from arp.db.models import Company, DataChange
from arp.domains.data_hub.master import to_match

MERGE = "merge"
OTHER = "Other"
MOVES = {  # what the merge dialog calls the rows of a table; every other table is `Other`
    "holdings": "Holdings", "documents": "Documents",
    "company_facts": "Values", "field_observations": "Values", "published_facts": "Values",
    "app_documents": "Votes and engagements",  # the engagement lists
}  # fmt: skip
VOTES = ("vote_", "stw_")
PARTS = ("document_chunks",)  # pieces of a document that is counted already


class GoBackInstead(ClientInputError):
    status_code = 409


def merge_companies(session: Session, keep: UUID, drop: UUID, by: Principal) -> DataChange:
    """Moves everything of `drop` to `keep` as one change. Raises ValueError when the pair cannot be merged."""
    refuse_unless_mergeable(session, keep, drop)
    kept, dropped = session.get_one(Company, keep).name, session.get_one(Company, drop).name
    payload = {"keep": str(keep), "keep_name": kept, "drop": str(drop), "drop_name": dropped, "company_ids": [str(keep), str(drop)]}
    with recording(session, MERGE, f"Merged {dropped} into {kept}", by, payload) as change:
        merge(session, keep, drop)
    return change


def merge_preview(session: Session, keep: UUID, drop: UUID) -> dict[str, int]:
    """How many rows the merge would move, by group. It runs the merge and rolls it back."""
    attempt = session.begin_nested()
    counts = merge(session, keep, drop)
    attempt.rollback()
    moves: Counter[str] = Counter()
    for key, rows in counts.items():  # key: `table.column`
        table, column = key.split(".", 1)
        if table not in PARTS and column != "closed":  # a closed value moves as well and is counted there
            moves["Votes and engagements" if table.startswith(VOTES) else MOVES.get(table, OTHER)] += rows
    return {what: moves[what] for what in dict.fromkeys([*MOVES.values(), OTHER]) if moves[what]}


def undo_change(session: Session, change_id: UUID, by: Principal) -> DataChange:
    change = session.get(DataChange, change_id)
    if change is not None and change.kind == RELEASE:
        raise GoBackInstead("Go back on the page Release.")
    undone = undo(session, change_id, by)
    to_match.after_undo(session, undone, by)
    return undone
