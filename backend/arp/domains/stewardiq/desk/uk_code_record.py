"""The sentences of the UK Stewardship Code report that are written from the record (spec `uk-stewardship-report`): the votes
of our own funds, the engagements of the year and what a person entered. No model takes part."""

from __future__ import annotations

from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.stewardiq.desk.report_record import ReportFigures
from arp.domains.stewardiq.desk.uk_code import PARTS
from arp.domains.stewardiq.desk.uk_code_notes import numbers
from arp.domains.stewardiq.vote_stats import OwnVotes, own_votes

NO_AI = "No text of this report was drafted with AI."


@kept
def votes_of(dsn: str, year: int) -> OwnVotes:
    with transaction(dsn) as session:
        return own_votes(session, year)


def code_texts(year: int, votes: OwnVotes, figures: ReportFigures, eligible_items: int | None) -> dict[str, str | None]:
    return {"glance": _glance(year, votes, figures), "principle_4": _voted(year, votes), "eligible": _eligible(votes, eligible_items)}


def ai_use(drafted: int, all_checked: bool) -> str:
    """How AI took part, the one sentence that depends on the other parts: `drafted` of them began as a draft by ARP."""
    if not drafted:
        return NO_AI
    text = f"ARP, the software of our stewardship team, drafted {drafted} of {len(PARTS)} texts of this report from our own records and documents."
    return f"{text} A person checked every one of them." if all_checked else text


def known_numbers(texts: dict[str, str | None], figures: ReportFigures) -> set[str]:
    """Every number of the record of the year."""
    pct = figures.with_goal_and_contacts.pct
    return numbers("\n".join([*filter(None, texts.values()), figures.model_dump_json(), f"{pct}%"]))


def _glance(year: int, votes: OwnVotes, figures: ReportFigures) -> str:
    said = []
    if votes.voted:
        said.append(f"voted on {_n(votes.voted, 'item')} at {_n(votes.meetings, 'shareholder meeting')}")
    if figures.engagements:
        said.append(f"held {_n(figures.engagements, 'engagement')} with {_n(figures.entities, 'company', 'companies')}")
    return f"In {year} we {' and '.join(said)}." if said else f"No votes and no engagements are recorded for {year}."


def _voted(year: int, votes: OwnVotes) -> str:
    if not votes.voted:
        return f"No votes are recorded for {year}."
    text = (f"In {year} we voted at {_n(votes.meetings, 'shareholder meeting')} on {_n(votes.voted, 'item')}. "
            f"We voted against management on {_n(votes.against, 'item')} ({_share(votes.against, votes.voted)}).")
    if votes.proposals:
        text += f" We supported {votes.supported:,} of {votes.proposals:,} shareholder proposals."
    return text


def _eligible(votes: OwnVotes, items: int | None) -> str | None:
    if items is None or items < votes.voted:  # votes loaded later can make the entered number too small
        return None
    return f"We voted on {votes.voted:,} of the {items:,} items we could have voted on ({_share(votes.voted, items)})."


def _share(part: int, of: int) -> str:
    return f"{100 * part / of:.1f}%"


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"
