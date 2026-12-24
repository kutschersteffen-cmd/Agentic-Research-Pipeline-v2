"""The votes of a shareholder meeting that wait for a person, as one Inbox task per meeting. A person decides them in Proxy Desk, next to
the filing, so the task lists them and has no buttons. A changed vote is a task of its own (`steward.py`)."""

from __future__ import annotations

from datetime import UTC, date, datetime

from arp.api.inbox.model import (
    Context,
    OpenTask,
    Part,
    PartFact,
    Place,
    Section,
    TaskDetail,
    not_found,
    place_for,
    seal,
    single,
    words,
)
from arp.db.session import transaction
from arp.domains.stewardiq import vote_store

WORKSPACE = "StewardIQ"
UNIT = ("vote", "votes")
IN_PROXY_DESK = "Decide these in Proxy Desk, next to the filing."


def _meetings(ctx: Context) -> dict[str, list[dict]]:
    """The waiting votes by task id."""
    found: dict[str, list[dict]] = {}
    with transaction(ctx.dsn) as s:
        for vote in vote_store.unrated_votes(s):
            found.setdefault(f"ballots:{vote['meeting_id']}", []).append(vote)
    return found


def _find(ctx: Context, task: str) -> list[dict]:
    votes = _meetings(ctx).get(task)
    if votes is None:
        raise not_found()
    return votes


def _due(vote: dict) -> date | None:
    """The last day to vote. A day that has passed is no deadline any more and must not lead the list."""
    at = vote["cutoff_at"] or vote["meeting_date"]
    return at.date() if at and at.date() >= datetime.now(UTC).date() else None


def _split(votes: list[dict]) -> tuple[list[dict], list[dict]]:
    """The votes the policy leaves to a person, and those with a proposal to confirm."""
    return [v for v in votes if v["policy_direction"] == "refer"], [v for v in votes if v["policy_direction"] != "refer"]


def _place(ctx: Context) -> Place:
    return Place(note=place_for(ctx.principal, role="analyst").note or IN_PROXY_DESK)


def _task(ctx: Context, task: str, votes: list[dict]) -> OpenTask:
    first, (decide, confirm) = votes[0], _split(votes)
    why = ", ".join(f"{len(part)} to {verb}" for part, verb in ((decide, "decide"), (confirm, "confirm")) if part)
    return OpenTask(id=task, title=f"Votes at {first['company'] or 'an unknown company'}", why=why, workspace=WORKSPACE,
                    href=f"#/proxybeacon/research?meeting={first['meeting_id']}", places=[_place(ctx)] * len(votes), unit=UNIT, due=_due(first),
                    since=max(v["created_at"] for v in votes))  # fmt: skip


def tasks(ctx: Context) -> list[OpenTask]:
    return [_task(ctx, task, votes) for task, votes in _meetings(ctx).items()]


def detail(ctx: Context, task: str) -> TaskDetail:
    row = _task(ctx, task, _find(ctx, task))
    return single(row, row.title)


def _line(vote: dict) -> str:
    text = ": ".join(part for part in (vote["item_number"], vote["description"]) if part) or "An item without a number or a text"
    return text if vote["policy_direction"] == "refer" else f"{text}. {words(vote['policy_direction'])}"


def part(ctx: Context, task: str, key: str) -> Part:
    votes = _find(ctx, task)
    row, first, (decide, confirm) = _task(ctx, task, votes), votes[0], _split(votes)
    days = (("Meeting", first["meeting_date"]), ("Vote by", first["cutoff_at"]))
    sections = (("The policy leaves these to you", decide), ("Proposed by the policy, to confirm", confirm))
    return seal(Part(title=row.title, href=row.href, note=row.places[0].note,
                     facts=[PartFact(label=label, value=f"{at.day} {at:%b %Y}") for label, at in days if at],
                     sections=[Section(title=title, lines=[_line(v) for v in group]) for title, group in sections if group]))  # fmt: skip
