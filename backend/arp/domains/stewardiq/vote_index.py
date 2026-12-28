"""The labels of all stored ballot items in memory (spec voting-dashboards, amendment A4), so that a filter by subject,
guideline, pillar or topic becomes a list of item ids for the SQL of `vote_stats`.

The labels are computed once and kept until the stamp changes: a new or changed row, or a changed rule."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Lock
from typing import Generic, TypeVar

from sqlalchemy import BigInteger, Text, cast, func, literal_column, select, union_all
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
_TABLES = (VoteMeetingModel, VoteItemModel, VoteDecisionModel, VoteMeetingFundModel, VoteFundModel)
_RULES = hashlib.sha256(
    repr((sorted(vote_labels.GUIDELINES.items()), vote_labels.SECTIONS)).encode() + Path(vote_labels.__file__).read_bytes()
).hexdigest()


def stamp(session: Session) -> str:
    """Changes with every row of the votes and of the companies they name."""
    return hashlib.sha256(f"{_rows_stamp(dsn_of(session))}{_RULES}".encode()).hexdigest()[:32]


@kept
def _rows_stamp(dsn: str) -> list[tuple]:
    """`xmin` is the transaction that wrote a row, so an update moves the sum too."""
    xmin = cast(cast(literal_column("xmin"), Text), BigInteger)
    parts = [select(literal_column(str(n)).label("n"), func.count(), func.sum(xmin)).select_from(t) for n, t in enumerate(_TABLES)]
    parts += [select(literal_column("-1"), func.count(), func.sum(xmin)).select_from(Company).where(Company.id.in_(select(VoteMeetingModel.company_uuid)))]
    parts += [select(literal_column("-2"), func.count(), func.sum(xmin)).select_from(StwCompanyModel).where(StwCompanyModel.company_id.in_(select(VoteMeetingModel.company_id)))]
    with transaction(dsn) as session:
        return sorted(tuple(r) for r in session.execute(union_all(*parts)))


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

    def get(self, stamp: str, make: Callable[[], T]) -> T:
        with self._lock:  # the first request after a load computes, the others wait for it
            if self._kept is None or self._kept[0] != stamp:
                self._kept = (stamp, make())
            return self._kept[1]


_labels: Kept[dict[str, Labels]] = Kept()


def labels(session: Session) -> dict[str, Labels]:
    """The labels of every item, by item id."""
    return _labels.get(stamp(session), lambda: _read_labels(session))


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
