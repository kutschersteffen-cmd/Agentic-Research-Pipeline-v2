"""The labels of all stored ballot items in memory (spec voting-dashboards, amendment A4), so that a filter by subject,
guideline, pillar or topic becomes a list of item ids for the SQL of `vote_stats`.

The labels are computed once and kept until the stamp changes: a new row, a changed value they or the fact file of
`vote_cube` read, or a changed rule."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Lock
from typing import Generic, TypeVar

from sqlalchemy import ColumnElement, Text, cast, func, literal, select, union_all
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from arp.db.engine import dsn_of
from arp.db.models import Company
from arp.db.postgres_models import (
    StwCompanyModel,
    VoteDecisionModel,
    VoteFundModel,
    VoteItemModel,
    VoteMeetingFundModel,
    VoteMeetingModel,
)
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.stewardiq import vote_labels
from arp.domains.stewardiq.vote_labels import Labels

T = TypeVar("T")
_M, _I, _D, _F, _C, _S = VoteMeetingModel, VoteItemModel, VoteDecisionModel, VoteFundModel, Company, StwCompanyModel
# What the labels and the fact file are made of. A change of any other column (the record date and cut-off of a meeting, say)
# leaves the stamp alone, so nothing is made again for it. A column that `vote_stats.facts` starts to read belongs here too.
_READ = {
    _M: (_M.meeting_id, _M.source, _M.company_id, _M.company_uuid, _M.issuer_name, _M.isin, _M.meeting_date, _M.meeting_type, _M.country),
    _I: (_I.item_id, _I.meeting_id, _I.description, _I.categories, _I.proponent),
    _D: (_D.decision_id, _D.item_id, _D.vote, _D.against_management, _D.rationale),
    VoteMeetingFundModel: (VoteMeetingFundModel.meeting_id, VoteMeetingFundModel.fund_id),
    _F: (_F.fund_id, _F.name, _F.family_name),
    _C: (_C.id, _C.name, _C.sector),
    _S: (_S.company_id, _S.sector),
}
_VOTED_ON = {_C: _C.id.in_(select(_M.company_uuid)), _S: _S.company_id.in_(select(_M.company_id))}
_RULES = hashlib.sha256(
    repr((sorted(vote_labels.GUIDELINES.items()), vote_labels.SECTIONS)).encode() + Path(vote_labels.__file__).read_bytes()
).hexdigest()


def stamp(session: Session) -> str:
    """Changes with every value that `_READ` names, of the votes and of the companies they name."""
    return hashlib.sha256(f"{_values_stamp(dsn_of(session))}{_RULES}".encode()).hexdigest()[:32]


@kept
def _values_stamp(dsn: str) -> list[tuple]:
    """Per table the number of rows and the sum of their hashes."""
    parts = [
        select(literal(n), func.count(), func.sum(_row_hash(*columns))).where(_VOTED_ON.get(table, literal(True)))
        for n, (table, columns) in enumerate(_READ.items())
    ]
    with transaction(dsn) as session:
        return sorted(tuple(r) for r in session.execute(union_all(*parts)))


def _row_hash(*columns) -> ColumnElement:
    """Hashed twice: a record's hash adds up the hashes of its columns, so in a sum over rows two swapped values cancel out."""
    return func.hashtextextended(cast(func.hash_record_extended(func.row(*columns), 0), Text), 0)


def _read_labels(session: Session) -> dict[str, Labels]:
    item, decision = VoteItemModel, VoteDecisionModel
    against = select(decision.item_id, func.bool_or(func.coalesce(decision.against_management, False)).label("against")).group_by(decision.item_id).subquery()
    latest = select(decision.item_id, decision.rationale).ext(distinct_on(decision.item_id)).order_by(decision.item_id, decision.decision_id.desc()).subquery()
    query = (
        select(item.item_id, item.description, item.categories, item.proponent, against.c.against, latest.c.rationale, VoteMeetingModel.source)
        .join(VoteMeetingModel, VoteMeetingModel.meeting_id == item.meeting_id)
        .outerjoin(against, against.c.item_id == item.item_id)
        .outerjoin(latest, latest.c.item_id == item.item_id)
    )
    return {
        r.item_id: vote_labels.label(r.description, r.categories or [], r.proponent, against=bool(r.against), reason=r.rationale, source=r.source)
        for r in session.execute(query)
    }


class Kept(Generic[T]):
    """What was made of the stored votes, kept until the stamp changes."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._kept: tuple[str, T] | None = None

    def get(self, stamp: Callable[[], str], make: Callable[[str], T]) -> T:
        with self._lock:  # the first request after a load computes, the others wait for it
            now = stamp()
            if self._kept is not None and self._kept[0] == now:
                return self._kept[1]
            value = make(now)
            if stamp() == now:  # else a write came in between, and `value` may hold it: a later change back would show it again
                self._kept = (now, value)
            return value


_labels: Kept[dict[str, Labels]] = Kept()


def labels(session: Session) -> dict[str, Labels]:
    """The labels of every item, by item id."""
    return _labels.get(lambda: stamp(session), lambda _stamp: _read_labels(session))


def matching_items(
    session: Session, *, pillar: Iterable[str], topic: Iterable[str], area: Iterable[str], guideline: Iterable[str]
) -> list[str] | None:
    """The ids of the items with these labels (values of one filter are OR-ed, filters AND-ed); None without a filter."""
    pillars, topics, areas, guidelines = set(pillar), set(topic), set(area), set(guideline)
    if not (pillars or topics or areas or guidelines):
        return None
    return [
        item_id
        for item_id, found in labels(session).items()
        if (not pillars or found.pillar in pillars)
        and (not topics or found.topic in topics)
        and (not areas or found.area in areas)
        and (not guidelines or any(g.id in guidelines for g in found.guidelines))
    ]
