"""What others said on the items of a researched meeting (spec proxy-desk): our own vote, our votes of earlier years and
the provider's recommendation. Our votes (`vds`) are meetings of their own, found by the company's ISIN and the day."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel, VoteProviderRecommendationModel
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_store import _meeting, item_text
from arp.stewardship import voting_rules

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


def others(s: Session, meeting_id: str) -> dict[str, dict]:
    """Per item `own` (our vote), `earlier` (our votes at the meetings of the years before) and `providers`."""
    meeting = _meeting(s, meeting_id)
    day, ours = _day(meeting), _own_meetings(s, meeting)
    own = _votes_by_name(s, ours[day]) if day in ours else {}
    before = {d.year: _votes_by_name(s, ours[d]) for d in sorted(ours) if day and day.year - EARLIER_YEARS <= d.year < day.year}
    items = s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id)).all()
    provided = s.scalars(select(VoteProviderRecommendationModel).where(VoteProviderRecommendationModel.item_id.in_([i.item_id for i in items]))).all()
    out = {}
    for item in items:
        names = _names(item)
        earlier = {str(year): _first(votes, names) for year, votes in sorted(before.items(), reverse=True)}
        out[item.item_id] = {
            "own": _first(own, names),
            "earlier": {year: vote for year, vote in earlier.items() if vote},
            "providers": {p.provider: p.recommendation for p in provided if p.item_id == item.item_id and p.recommendation},
        }
    return out


def _first(votes: dict[tuple, str], names: list[tuple]) -> str | None:
    return next((votes[n] for n in names if n in votes), None)
