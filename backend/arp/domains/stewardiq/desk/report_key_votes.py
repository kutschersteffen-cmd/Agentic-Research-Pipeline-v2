"""The key votes of the UK Stewardship Code report (spec `uk-stewardship-report`, slice 4): votes of our own funds that a person
picked, with the result only a person knows."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from arp.db.session import transaction
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.vote_stats import own_lines

MAX_KEY_VOTES = 10


class KeyVote(BaseModel):
    item_id: str
    result: Literal["passed", "not_passed", "withdrawn"] | None = None


class KeyVoteLine(KeyVote):
    """With what our records say of it."""

    company: str
    day: date | None
    item: str
    proponent: str
    vote: str
    against_management: bool
    reason: str | None


def key_vote_lines(dsn: str, year: int, picked: list[KeyVote]) -> list[KeyVoteLine]:
    """In the order they were picked, without those that are no votes of our own in the year (any more)."""
    if not picked:
        return []
    with transaction(dsn) as session:
        found = {line["item_id"]: line for line in own_lines(session, year, [v.item_id for v in picked])}
    return [
        KeyVoteLine(
            **v.model_dump(), company=line["company"], day=line["meeting_date"], item=line["description"] or "", proponent=line["proponent"],
            vote=line["vote"], against_management=line["against_management"], reason=line["rationale"] or None)
        for v in picked if (line := found.get(v.item_id))]


def changed_key_votes(dsn: str, year: int, picked: list[KeyVote]) -> list[KeyVote]:
    once = list({v.item_id: v for v in picked}.values())
    if len(key_vote_lines(dsn, year, once)) < len(once):
        raise DeskError(422, f"This vote is not in our records of {year}.")
    return once
