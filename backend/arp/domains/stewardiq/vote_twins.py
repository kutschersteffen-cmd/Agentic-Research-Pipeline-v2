"""What others said on the items of a researched meeting (spec proxy-desk): our own vote, our votes of earlier years and
the provider's recommendation. Our votes (`vds`) are meetings of their own, found by the company's ISIN and the day."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, date

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    VoteDecisionModel,
    VoteItemModel,
    VoteMeetingModel,
    VoteNpxRowModel,
    VoteProviderRecommendationModel,
)
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_store import _meeting, item_text
from arp.stewardship import voting_rules
from arp.stewardship.npx_load import SOURCE as FILING_SOURCE

EARLIER_YEARS = 2


def _names(item: VoteItemModel) -> list[tuple]:
    """What an item is recognised by in another list of the same meeting: its text, else its kind and director."""
    text = " ".join((item.description or "").split()).casefold()
    read = item_text(item)
    kind, director = voting_rules.classify(read.description, list(read.categories), read.proponent)
    names = [("text", text)] if text else []
    return names if kind == "other" else [*names, (kind, (director or "").casefold())]


def _votes_by_name(s: Session, meeting_id: str) -> dict[tuple, str]:
    """The vote of each item under its names; a name that two items share names neither."""
    rows = s.execute(select(VoteItemModel, VoteDecisionModel.vote).join(VoteDecisionModel, VoteDecisionModel.item_id == VoteItemModel.item_id)
                     .where(VoteItemModel.meeting_id == meeting_id)).all()  # fmt: skip
    named = [(name, vote) for item, vote in rows for name in _names(item)]
    count = Counter(name for name, _ in named)
    return {name: vote for name, vote in named if count[name] == 1}


def _votes_on(s: Session, meeting_id: str) -> dict[str, str]:
    """The vote on each item of the meeting; an item with different votes is left out."""
    votes: dict[str, set[str]] = defaultdict(set)
    for item_id, vote in s.execute(select(VoteDecisionModel.item_id, VoteDecisionModel.vote)
                                   .join(VoteItemModel, VoteItemModel.item_id == VoteDecisionModel.item_id).where(VoteItemModel.meeting_id == meeting_id)):  # fmt: skip
        votes[item_id].add(vote)
    return {item_id: next(iter(cast)) for item_id, cast in votes.items() if len(cast) == 1}


def _day(meeting: VoteMeetingModel) -> date | None:
    return meeting.meeting_date.astimezone(UTC).date() if meeting.meeting_date else None


def _own_meetings(s: Session, meeting: VoteMeetingModel) -> dict[date, str]:
    """Our meetings of the company up to this day; a day with two of them is left out."""
    day = _day(meeting)
    if meeting.isin is None or day is None:
        return {}
    ours = s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.isin == meeting.isin, VoteMeetingModel.source == HOUSE_SOURCE)).all()
    days = Counter(_day(m) for m in ours)
    return {_day(m): m.meeting_id for m in ours if _day(m) and _day(m) <= day and days[_day(m)] == 1}


def _unique_names(items: list[VoteItemModel]) -> dict[tuple, str]:
    """name -> item id; a name that two items share names neither."""
    named = [(name, item.item_id) for item in items for name in _names(item)]
    count = Counter(name for name, _ in named)
    return {name: item_id for name, item_id in named if count[name] == 1}


def filing_votes(s: Session, meeting_ids: list[str]) -> dict[str, list[str]]:
    """Per item of our own meetings among these, what the index fund voted on it: its filed meeting has the same ISIN and day,
    and the item goes by the same name. A day with two filed meetings of the company is left out."""
    ours = s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.meeting_id.in_(meeting_ids), VoteMeetingModel.source == HOUSE_SOURCE)).all()
    if not ours:
        return {}
    filed: dict[tuple, list[str]] = defaultdict(list)
    for m in s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.source == FILING_SOURCE, VoteMeetingModel.isin.in_({m.isin for m in ours if m.isin}))):
        filed[m.isin, _day(m)].append(m.meeting_id)
    pairs = {m.meeting_id: found[0] for m in ours if _day(m) and len(found := filed.get((m.isin, _day(m)), [])) == 1}
    items: dict[str, list[VoteItemModel]] = defaultdict(list)
    for item in s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id.in_([*pairs, *pairs.values()]))):
        items[item.meeting_id].append(item)
    quarantined = select(VoteNpxRowModel.decision_id).where(VoteNpxRowModel.status == "quarantined", VoteNpxRowModel.decision_id.is_not(None))
    votes: dict[str, list[str]] = defaultdict(list)
    for item_id, vote in s.execute(
        select(VoteDecisionModel.item_id, VoteDecisionModel.vote).join(VoteItemModel, VoteItemModel.item_id == VoteDecisionModel.item_id)
        .where(VoteItemModel.meeting_id.in_(pairs.values()), VoteDecisionModel.decision_id.not_in(quarantined))
    ):  # fmt: skip
        votes[item_id].append(vote)
    out = {}
    for own_id, filed_id in pairs.items():
        theirs = _unique_names(items[filed_id])
        for name, item_id in _unique_names(items[own_id]).items():
            if name in theirs and theirs[name] in votes:
                out.setdefault(item_id, votes[theirs[name]])
    return out


def others(s: Session, meeting_id: str) -> dict[str, dict]:
    """Per item `own` (our vote), `earlier` (our votes at the meetings of the years before) and `providers`."""
    meeting = _meeting(s, meeting_id)
    day, ours = _day(meeting), _own_meetings(s, meeting)
    is_own = meeting.source == HOUSE_SOURCE
    cast = _votes_on(s, meeting_id) if is_own else {}
    own = _votes_by_name(s, ours[day]) if day in ours and not is_own else {}
    before = {d.year: _votes_by_name(s, ours[d]) for d in sorted(ours) if day and day.year - EARLIER_YEARS <= d.year < day.year}
    items = s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id)).all()
    provided = s.scalars(select(VoteProviderRecommendationModel).where(VoteProviderRecommendationModel.item_id.in_([i.item_id for i in items]))).all()
    out = {}
    for item in items:
        names = _names(item)
        earlier = {str(year): _first(votes, names) for year, votes in sorted(before.items(), reverse=True)}
        out[item.item_id] = {
            "own": cast.get(item.item_id) if is_own else _first(own, names),
            "earlier": {year: vote for year, vote in earlier.items() if vote},
            "providers": {p.provider: p.recommendation for p in provided if p.item_id == item.item_id and p.recommendation},
        }
    return out


def _first(votes: dict[tuple, str], names: list[tuple]) -> str | None:
    return next((votes[n] for n in names if n in votes), None)
