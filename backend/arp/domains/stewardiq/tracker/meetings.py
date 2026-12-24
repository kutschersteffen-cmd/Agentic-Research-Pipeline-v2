"""What the control knows of a meeting and what follows from it: its company, its entry in the tracker, who leads it and which
reminder is due. Nothing here reads or stores."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Literal, NamedTuple

from pydantic import BaseModel

from arp.domains.stewardiq.desk.calendars import company_first_in, company_in, names_to_find
from arp.domains.stewardiq.desk.our_companies import OurCompanies
from arp.domains.stewardiq.tracker.aladdin import Code, Entry
from arp.domains.stewardiq.tracker.outlook import Event, Person

REMINDERS = (7, 14, 21)  # days after the meeting
WEEK = 7
NEAR = timedelta(days=7)  # an entry this close to the meeting is the one of the meeting
WRITTEN_WITHIN = timedelta(days=30)  # the same when only the day it was published is known, which comes after the meeting

State = Literal["missing", "to_check", "upcoming", "in_tracker", "dismissed"]


class Reminder(BaseModel):
    step: int  # 1 to 3 remind the lead, 4 tells the line manager
    at: str
    to: str
    lead: str = ""  # the address of who led the meeting then; a new lead starts with the first reminder
    state: Literal["sending", "sent", "failed"]  # `sending` that stays: the worker stopped or the answer was lost, the mail may be out


class Dismissal(BaseModel):
    by: str
    at: str
    reason: str


class Meeting(BaseModel):
    """One event of the watched calendar with what people and the control added to it."""

    event: Event
    company_uuid: str | None = None  # only when a person picked it
    confirmed_by: str | None = None  # a person says that this is an engagement
    lead: str | None = None  # only when a person picked them
    entry_id: str | None = None  # linked by a person or created by ARP
    entry_by: str | None = None
    creating_since: str | None = None
    create_unsure: bool = False  # a create call went out and nobody knows whether Aladdin has the entry
    dismissed: Dismissal | None = None
    reminders: list[Reminder] = []


class TeamMember(BaseModel):
    name: str
    email: str
    manager_name: str = ""
    manager_email: str = ""


class Judged(NamedTuple):
    """A meeting as it stands today."""

    meeting: Meeting
    state: State
    company_uuid: str | None
    entry: Entry | None
    lead: str | None
    problem: str | None


class Known(NamedTuple):
    ours: OurCompanies
    entries: list[Entry]
    team: list[TeamMember]
    own_domains: set[str]  # of the watched mailbox and of the team


def member(team: list[TeamMember], name: str | None) -> TeamMember | None:
    return next((m for m in team if name and m.name.lower() == name.lower()), None)


def judged(meetings: dict[str, Meeting], known: Known, on: date) -> dict[str, Judged]:
    names = names_to_find(known.ours.names)
    companies = {key: m.company_uuid or company_in(" | ".join([m.event.title, *(f"{p.name} {p.email}" for p in m.event.people)]), names)
                 for key, m in meetings.items()}
    entries = _entries_of(meetings, companies, known, on)
    return {key: _judge(m, companies[key], entries.get(key), known, on) for key, m in meetings.items()}


def _judge(m: Meeting, company: str | None, entry: Entry | None, known: Known, on: date) -> Judged:
    lead = m.lead or _lead(m, company, known)
    problem = None
    if not company:
        problem = "No company recognised"
    elif not m.confirmed_by and not any(_outside(p, known.own_domains) for p in m.event.people):
        problem = "Nobody from outside is invited"
    if m.dismissed:
        state: State = "dismissed"
    elif m.entry_id or entry:
        state = "in_tracker"
    elif date.fromisoformat(m.event.day) >= on:
        state = "upcoming"
    else:
        state = "to_check" if problem else "missing"
    if state == "missing" and not lead:
        problem = "No engagement lead known"
    elif state == "missing" and not member(known.team, lead):
        problem = f"No e-mail address for {lead}"
    return Judged(m, state, company, entry, lead, problem)


def domain_of(email: str) -> str:
    return email.rpartition("@")[2].lower()


def _outside(p: Person, own_domains: set[str]) -> bool:
    return bool(p.email) and domain_of(p.email) not in own_domains


def _lead(m: Meeting, company: str | None, known: Known) -> str | None:
    """Who leads the open engagement, else who has the company on the list, else the first of our team in the meeting."""
    engaged = (e.lead for e in known.ours.engagements if company and e.company_uuid == company)
    listed = (e.lead for e in known.ours.listed if company and e.company_uuid == company)
    invited = (t.name for p in m.event.people for t in known.team if p.email == t.email.lower())
    return next(filter(None, (*engaged, *listed, *invited)), None)


# --- meetings and entries


def _isin_codes(ours: OurCompanies) -> dict[str, str]:
    """The company of each ISIN and of the CUSIP or national number inside it."""
    return {code: company for company, row in ours.rows.items() if row["isin"] for code in (row["isin"], row["isin"][2:11])}


def codes_of(entries: list[Entry], ours: OurCompanies) -> dict[str, Code]:
    """The code Aladdin uses for a company, learned from the entries whose title starts with its name and that are about one company
    only. A name further on in a title says little: a "Peer review against Company X" is about another company."""
    names, by_isin = names_to_find(ours.names), _isin_codes(ours)
    seen: dict[str, Counter] = {}
    for e in entries:
        company = company_first_in(e.subject, names)
        if company and len(e.codes) == 1 and by_isin.get(e.codes[0].value, company) == company:
            seen.setdefault(company, Counter())[e.codes[0].kind, e.codes[0].value] += 1
    return {company: Code(kind=kind, value=value) for company, counts in seen.items() for (kind, value), _ in counts.most_common(1)}


def code_for(company: str, known: Known) -> Code | None:
    """The CUSIP inside a US or Canadian ISIN, else the ISIN, else the learned code. A person sees it before the entry is created."""
    if isin := (known.ours.rows.get(company) or {}).get("isin"):
        return Code(kind="assetId", value=isin[2:11] if isin[:2] in ("US", "CA") else isin)
    return codes_of(known.entries, known.ours).get(company)


def companies_of(entries: list[Entry], ours: OurCompanies) -> dict[str, str]:
    """The company of each entry, by its code or else by the name in its title."""
    names = names_to_find(ours.names)
    by_code = {code.value: company for company, code in codes_of(entries, ours).items()} | _isin_codes(ours)
    found = {e.id: next((by_code[c.value] for c in e.codes if c.value in by_code), None) or company_in(e.subject, names) for e in entries}
    return {entry_id: company for entry_id, company in found.items() if company}


def _entries_of(meetings: dict[str, Meeting], companies: dict[str, str | None], known: Known, on: date) -> dict[str, Entry]:
    """The entry of each meeting: the linked one, else the nearest of the same company. One entry stands for one meeting."""
    by_id = {e.id: e for e in known.entries}
    found = {key: by_id[m.entry_id] for key, m in meetings.items() if m.entry_id in by_id}
    taken = {m.entry_id for m in meetings.values() if m.entry_id}
    about = companies_of(known.entries, known.ours)
    pairs = sorted(
        (apart, key, e.id) for key, m in meetings.items() if companies[key] and not m.entry_id and not m.dismissed and date.fromisoformat(m.event.day) <= on
        for e in known.entries if about.get(e.id) == companies[key] and (apart := _apart(e, date.fromisoformat(m.event.day))) is not None)
    for _, key, entry_id in pairs:
        if key not in found and entry_id not in taken:
            found[key] = by_id[entry_id]
            taken.add(entry_id)
    return found


def _apart(e: Entry, met: date) -> timedelta | None:
    """How far the entry is from the meeting, or None when it cannot be its entry."""
    apart = date.fromisoformat(e.day) - met
    if e.day_of_meeting:
        return abs(apart) if abs(apart) <= NEAR else None
    return apart if timedelta(0) <= apart <= WRITTEN_WITHIN else None


# --- reminders


class Due(NamedTuple):
    step: int
    on: date


def next_step(m: Meeting, escalate_after: int, lead: str) -> Due | None:
    """The next mail for a meeting without an entry and its day; `lead` is the address of who leads it now. Each comes a week after the one before at the earliest, so that a
    control that starts late still sends three reminders before it goes to the line manager."""
    out = [r for r in m.reminders if r.state != "failed" and r.lead == lead]
    step = len(out) + 1
    days = (*REMINDERS, escalate_after)
    if step > len(days):
        return None
    planned = date.fromisoformat(m.event.day) + timedelta(days=days[step - 1])
    if out:
        planned = max(planned, date.fromisoformat(out[-1].at[:10]) + timedelta(days=WEEK))
    return Due(step, planned)
