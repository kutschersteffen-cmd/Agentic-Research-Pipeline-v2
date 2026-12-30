"""Merging two companies as a recorded change, and taking a change back (spec data-hub, slice 1)."""

from __future__ import annotations

from collections import Counter
from uuid import UUID

from sqlalchemy import delete, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.db.change_journal import RELEASE, recording, undo
from arp.db.companies import merge
from arp.db.company_merge import ENGAGEMENT_LISTS, refuse_unless_mergeable
from arp.db.models import Company, DataChange
from arp.db.postgres_models import CompanyLogoModel
from arp.domains.data_hub.master import to_match
from arp.domains.data_hub.master.companies import country_of, identifiers_of
from arp.domains.data_hub.states.store import refuse_while_writing

MERGE = "merge"
OTHER = "Other"
MOVES = {  # what the merge dialog calls the rows of a table; every other table is `Other`
    "holdings": "Holdings", "documents": "Documents",
    "company_facts": "Values", "field_observations": "Values", "published_facts": "Values",
    "app_documents": "Votes and engagements",  # the engagement lists
}  # fmt: skip
VOTES = ("vote_", "stw_")
# Rows of `:keep` that hang on a security, an ISIN or a meeting of `:drop`: (table, key, company column, condition), in
# the order in which one follows from the other. After an undo these are the rows loaded since the merge.
_ISIN_OF_DROP = """EXISTS (SELECT 1 FROM company_identifiers i WHERE i.company_id = :drop AND i.scheme = 'ISIN'
    AND i.valid_to IS NULL AND i.value = upper(regexp_replace(t.isin, '\\s', '', 'g')))"""
FOLLOWERS = (
    ("securities", "security_id", "company_uuid", _ISIN_OF_DROP),
    ("holdings", "id", "company_id", "EXISTS (SELECT 1 FROM securities s WHERE s.security_id = t.security_id AND s.company_uuid = :drop)"),
    ("vote_meetings", "meeting_id", "company_uuid", _ISIN_OF_DROP),
    ("vote_items", "item_id", "company_uuid", "EXISTS (SELECT 1 FROM vote_meetings m WHERE m.meeting_id = t.meeting_id AND m.company_uuid = :drop)"),
    ("vote_decisions", "decision_id", "company_uuid", "EXISTS (SELECT 1 FROM vote_items i WHERE i.item_id = t.item_id AND i.company_uuid = :drop)"),
)
TEXT_ID_BACK = {  # the follower's text id goes back with it; a meeting has one only where the stewardship company exists
    "securities": ":drop_id", "vote_meetings": "(SELECT company_id FROM stw_companies WHERE company_id = :drop_id)",
}  # fmt: skip
PARTS = ("document_chunks",)  # pieces of a document that is counted already


class GoBackInstead(ClientInputError):
    status_code = 409


def merge_companies(session: Session, keep: UUID, drop: UUID, by: Principal) -> DataChange:
    """Moves everything of `drop` to `keep` as one change. Raises ValueError when the pair cannot be merged."""
    refuse_while_writing(session)
    refuse_unless_mergeable(session, keep, drop)
    kept, dropped = session.get_one(Company, keep).name, session.get_one(Company, drop).name
    payload = {
        "keep": str(keep), "keep_name": kept, "drop": str(drop), "drop_name": dropped,
        "company_ids": [str(keep), str(drop)],
        "drop_known_by": _known_by(session, drop),
        "apart": _apart(session, keep, drop),  # the undo leaves these where they are
    }  # fmt: skip
    with recording(session, MERGE, f"Merged {dropped} into {kept}", by, payload) as change:
        merge(session, keep, drop)
    return change


def _known_by(session: Session, company_id: UUID) -> str:
    """Tells the company from another of the same name: an identifier, else its country."""
    current = [i for i in identifiers_of(session, [company_id])[company_id] if i.valid_to is None]
    return f"{current[0].scheme} {current[0].value}" if current else country_of(session.get_one(Company, company_id)) or ""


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
    refuse_while_writing(session)
    change = session.get(DataChange, change_id)
    if change is not None and change.kind == RELEASE:
        raise GoBackInstead("Go back on the page Release.")
    if change is not None and change.kind == MERGE:
        return _undo_merge(session, change, by)
    undone = undo(session, change_id, by)
    to_match.after_undo(session, undone, by)
    return undone


def _undo_merge(session: Session, change: DataChange, by: Principal) -> DataChange:
    keep, drop = change.payload["keep"], change.payload["drop"]
    undone = undo(session, change.change_id, by, keep_inserted=("stw_companies",), mend=lambda *row: _mend(keep, drop, *row))
    _send_followers_back(session, keep, drop, change.payload["apart"])
    _drop_unused_stewardship_company(session, change.change_id)
    # The logo may be the other company's, and the journal does not hold logos. Both show initials until the next load.
    session.execute(delete(CompanyLogoModel).where(CompanyLogoModel.company_id.in_([UUID(keep), UUID(drop)])))
    return undone


def _apart(session: Session, keep: UUID, drop: UUID) -> dict[str, list]:
    """Rows that already belonged to `keep` before the merge although they hang on something of `drop`."""
    ids = {"keep": keep, "drop": drop}
    found = {table: session.scalars(text(f"SELECT t.{key} FROM {table} t WHERE t.{column} = :keep AND {hangs}"), ids).all()
             for table, key, column, hangs in FOLLOWERS}
    return {table: list(keys) for table, keys in found.items() if keys}


def _send_followers_back(session: Session, keep: str, drop: str, apart: dict[str, list]) -> None:
    """Holdings and votes loaded after the merge went to `keep` because of an ISIN or security that is `drop`'s again."""
    ids = {"keep": UUID(keep), "drop": UUID(drop), "keep_id": keep, "drop_id": drop}
    for table, key, column, hangs in FOLLOWERS:
        text_id = f", company_id = CASE WHEN t.company_id = :keep_id THEN {TEXT_ID_BACK[table]} ELSE t.company_id END" if table in TEXT_ID_BACK else ""
        session.execute(
            text(f"UPDATE {table} t SET {column} = :drop{text_id} WHERE t.{column} = :keep AND {hangs} AND NOT t.{key} = ANY(:apart)"),
            ids | {"apart": apart.get(table, [])})


def _drop_unused_stewardship_company(session: Session, change_id: UUID) -> None:
    """The stewardship company the merge added goes again, unless it was edited or something was filed under it since."""
    try:
        with session.begin_nested():
            session.execute(text("""DELETE FROM stw_companies t USING change_journal j
                WHERE j.change_id = :change AND j.table_name = 'stw_companies' AND j.op = 'I' AND to_jsonb(t) = j.new_row"""), {"change": change_id})
    except IntegrityError:  # a row still names it
        pass


def _mend(keep: str, drop: str, table: str, old: dict, new: dict, now: dict) -> dict | None:
    if table == "app_documents" and now["namespace"] in ("alert_rules", "portfolio_groups"):
        return _mend_document(old["payload"], new["payload"], now["payload"])
    return _mend_engagement_list(keep, drop, table, old, new, now)


def _mend_document(was: dict, wrote: dict, payload: dict) -> dict | None:
    """Only the fields the merge changed go back, unless one of them was edited as well."""
    changed = {key: value for key, value in was.items() if wrote.get(key) != value}
    if any(payload.get(key) != wrote.get(key) for key in changed):
        return None
    return {"payload": {**payload, **changed}}


def _mend_engagement_list(keep: str, drop: str, table: str, old: dict, new: dict, now: dict) -> dict | None:
    """An engagement list is one row: entries of other companies may have changed since. Only the entries of the two
    companies and the history lines the merge rewrote go back, unless one of them was changed as well."""
    if table != "app_documents" or now["namespace"] != ENGAGEMENT_LISTS:
        return None
    was, wrote, payload = old["payload"], new["payload"], now["payload"]

    def of_the_two(entries: list[dict]) -> list[dict]:
        return [e for e in entries if e["company_uuid"] in (keep, drop)]

    if of_the_two(payload["entries"]) != of_the_two(wrote["entries"]):
        return None
    history = list(payload.get("history", []))
    for i, (before, after) in enumerate(zip(was.get("history", []), wrote.get("history", []), strict=True)):
        if before != after:
            if history[i:i + 1] != [after]:
                return None
            history[i] = before
    others = [e for e in payload["entries"] if e["company_uuid"] not in (keep, drop)]
    return {"payload": {**payload, "entries": of_the_two(was["entries"]) + others, "history": history}}
