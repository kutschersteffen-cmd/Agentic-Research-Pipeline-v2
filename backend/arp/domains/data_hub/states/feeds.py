"""How current each feed is (spec `data-hub`, decision 13): what is in use, what the new or waiting state brings, and the month end
it should have."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.core.months import month_end, previous_month_end
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.picture import Picture
from arp.domains.data_hub.states.points import counted
from arp.domains.data_hub.states.store import day

NAMES: dict[views.FeedName, str] = {
    "security_master": "Security Master", "holdings": "Holdings", "index": "Index weights", "esg": "ESG data", "news": "News", "dataset": "Argus datasets",
}  # fmt: skip
_MONTHLY = ("holdings", "index", "esg")
NEWS_DAYS = 7
SIMULATED = "simulated"  # the source of made-up ESG values: no data


def source_name(feed: views.FeedName, source_id: str) -> str:
    """The name of a load that has only the id of its source."""
    if source_id == "default":
        return NAMES[feed]
    if source_id == SIMULATED:
        return "Simulated ESG data"
    return f"{NAMES[feed]} ({source_id})" if feed == "esg" else source_id


@dataclass
class FeedFacts:
    details: dict[views.FeedName, str]
    in_use: dict[views.FeedName, str | None]
    loads: list[views.HubLoad]  # the history, newest first
    can_pull: dict[views.FeedName, bool]

    @classmethod
    def read(cls, session: Session, settings: Settings, picture: Picture, counts: views.StateCounts, loads: list[views.HubLoad]) -> FeedFacts:
        articles, newest = session.execute(text("SELECT COUNT(*), MAX(payload->>'published_at') FROM portfolio_events WHERE stream = 'news'")).one()
        indices = [s for s in picture.in_use if s.kind == "index"]
        issuers = len({row.issuer_key for row in picture.finder_in_use.master})
        datasets = {(load.source_id, load.as_of) for load in _released(loads, "dataset")}
        return cls(
            details={
                "security_master": counted(issuers, "company", "companies"),
                "holdings": f"{counted(counts.portfolios, 'portfolio', 'portfolios')}, {counted(counts.positions, 'position', 'positions')}",
                "index": counted(len(indices), "index", "indices"),
                "esg": f"{counts.esg_companies:,} of {counted(counts.companies, 'company held', 'companies held')}",
                "news": counted(articles, "article", "articles"),
                "dataset": counted(len(datasets), "dataset", "datasets"),
            },
            in_use={
                "security_master": max((load.loaded_at[:10] for load in _released(loads, "security_master")), default=None) if issuers else None,
                "holdings": max((s.as_of for s in picture.in_use if s.kind == "portfolio"), default=None),
                "index": max((s.as_of for s in indices), default=None),
                "esg": max((load.as_of or "" for load in _released(loads, "esg")), default=None) if counts.esg_companies else None,
                "news": newest[:10] if newest else None,
                "dataset": max((load.as_of or "" for load in _released(loads, "dataset")), default=None),
            },
            loads=loads,
            can_pull={"esg": bool(settings.esg_api_base_url and settings.esg_api_token), "news": bool(settings.news_api_client_id and settings.news_api_client_secret)},
        )


def _released(loads: list[views.HubLoad], feed: str) -> list[views.HubLoad]:
    """A later state that brings nothing for a feed leaves the earlier load in use."""
    return [load for load in loads if load.feed == feed and load.status in ("in_use", "earlier") and load.source_id != SIMULATED]


def feed_rows(facts: FeedFacts, today: date) -> list[views.HubFeed]:
    return [_feed_row(feed, facts, today) for feed in NAMES]


def _feed_row(feed: views.FeedName, facts: FeedFacts, today: date) -> views.HubFeed:
    in_use, needed = facts.in_use[feed], previous_month_end(today) if feed in _MONTHLY else None
    of_feed = [load for load in facts.loads if load.feed == feed]
    coming = [load for load in of_feed if load.status in ("new", "waiting")]
    status, status_text = _status(feed, in_use, needed, of_feed, today)
    return views.HubFeed(
        feed=feed, name=NAMES[feed], detail=facts.details[feed] if in_use else "", in_use_as_of=in_use,
        new_as_of=max((load.as_of or load.loaded_at[:10] for load in coming), default=None), needed_as_of=needed, status=status, status_text=status_text,
        channel="argus" if feed == "dataset" else "api" if feed == "news" or facts.can_pull.get(feed) else "file", can_pull=facts.can_pull.get(feed, False))  # type: ignore[arg-type]


def _status(feed: views.FeedName, in_use: str | None, needed: str | None, loads: list[views.HubLoad], today: date) -> tuple[str, str]:
    """`loads`: those of the feed, newest first."""
    if loads and loads[0].status == "rejected":
        return "failed", "Last load was refused" if loads[0].file_name else "Last pull failed"
    for status, status_text in (("new", "In the new state"), ("waiting", "Waits for release")):
        if any(load.status == status for load in loads):
            return status, status_text
    if in_use is None:
        made_up = sum(1 for load in loads if load.source_id == SIMULATED and load.status in ("in_use", "earlier"))
        return "empty", f"{made_up} simulated load{'' if made_up == 1 else 's'}, no file loaded yet" if made_up else "Not loaded yet"
    if feed == "news":
        old = (today - date.fromisoformat(in_use)).days > NEWS_DAYS
        return ("behind", f"No article since {day(in_use)}") if old else ("current", "Current")
    return ("behind", f"{day(needed)} is missing") if needed and in_use < needed else ("current", "Current")


def coming_up(picture: Picture, loads: list[views.HubLoad], today: date) -> list[views.ExpectedData]:
    """What the end of this month brings, for the feeds that have data."""
    there = {"holdings": any(s.kind == "portfolio" for s in picture.in_use), "index": any(s.kind == "index" for s in picture.in_use), "esg": bool(_released(loads, "esg"))}
    as_of = month_end(today.isoformat())
    return [views.ExpectedData(feed=feed, title=f"{NAMES[feed]} for {day(as_of)}", as_of=as_of) for feed in _MONTHLY if there[feed]]  # type: ignore[index, arg-type]
