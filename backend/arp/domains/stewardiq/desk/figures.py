"""The engagement figures of a year (spec `engagement-desk`, slice 3): the list, the engagements with an answer, the contacts
and how much of the financed emissions a Transition engagement covers (decisions 4 and 5). The page draws every chart from
this one answer."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterable
from datetime import date
from typing import Literal, NamedTuple

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.core.gics import sector_name
from arp.core.regions import region_of
from arp.db.session import transaction
from arp.domains.data_hub.public import HeldOn, held_companies
from arp.domains.stewardiq.company_stewardship import OPEN_ENGAGEMENT, STEPS, step_dates
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS, OF_THESE, Escalation, Purpose, today
from arp.domains.stewardiq.desk.escalation import logs_of
from arp.domains.stewardiq.desk.list_view import registry_rows
from arp.domains.stewardiq.desk.lists import EngagementLists, Entry
from arp.domains.stewardiq.desk.record import (
    NO_RECORD,
    CompanyRecord,
    Contact,
    Engagement,
    Objective,
    contacts_in,
    contacts_of,
    engagement_of,
    objectives_of,
    records_of,
    result_in,
    state_in,
)
from arp.domains.stewardiq.desk.target_path import EngagementTargets, engagement_targets, target_on, target_path
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.war_room import _rows

TRANSITION = "transition"


class FigureCompany(BaseModel):
    company_uuid: str
    name: str
    sector: str
    region: str
    themes: list[str]
    state: Literal["engaged", "written", "none"]
    engaged_on: str | None


class FigureEngagement(BaseModel):
    engagement_id: str
    company_uuid: str | None  # null when the engagement belongs to no registry company
    company: str
    sector: str
    region: str
    theme_id: str
    purpose: Purpose
    answered_on: str
    step: str | None  # reached by the end of the year; null for an information talk
    escalation: list[Escalation]
    result: Literal["reached", "partly", "not_reached", "finished", "still_open", "information", "no_goal"] | None
    joint: Literal["waiting", "active"] | None
    simulated: bool = False


class ContactCounts(BaseModel):
    call: int
    meeting: int
    letter: int
    email: int
    shareholder_meeting: int
    other: int  # filings and notes; they count in no other number


class CoveredPoint(BaseModel):
    date: str
    covered_pct: float | None  # null without holdings on that day
    target_pct: float | None


class EmissionsCompany(BaseModel):
    company_uuid: str
    name: str
    sector: str
    region: str
    held_eur: float
    financed_t: float
    share_pct: float
    since: str | None  # the first answer in the year on a Transition engagement


class Emissions(BaseModel):
    """`as_of`, `coverage_pct`, `total_t` and `companies` are those of the last point."""

    as_of: str | None
    coverage_pct: float | None  # how much of the held value has an emission value
    total_t: float | None
    without_value: int
    simulated: bool = False  # a held position used, or a Transition engagement that counts as covering, is simulated
    points: list[CoveredPoint]
    companies: list[EmissionsCompany]  # the largest first


class EngagementFigures(BaseModel):
    year: int
    version: int  # of the target path
    list: list[FigureCompany]
    engagements: list[FigureEngagement]
    contacts: ContactCounts
    emissions: Emissions | None  # null for a user who may not see holdings
    target: list[float] | None  # at the end of March, June, September and December
    targets: EngagementTargets  # how many engagements to hold, with their own version
    simulated: bool
    contacts_simulated: bool = False  # a counted contact is simulated
    open: int = 0  # engagements that are not closed and have no answer in the year; 0 for a year that is over


class _Answered(NamedTuple):
    """An engagement with an answered contact in the year."""

    row: dict
    engagement: Engagement
    on: str
    objectives: list[Objective]
    transitions: list[dict]
    promises: list[dict]
    escalation: list[dict]


def figures(dsn: str, year: int, sees_holdings: bool) -> EngagementFigures:
    path, entries = target_path(dsn, year), EngagementLists(dsn).get(year).entries
    held = held_companies(dsn, days_of(year, today())) if sees_holdings else None
    with transaction(dsn) as session:
        rows = _rows(session, ENGAGEMENTS)
        contacts = contacts_of(session, [r["engagement_id"] for r in rows])
        answered = _answered(session, year, rows, contacts)
        listed = [e.company_uuid for e in entries]
        records = records_of(session, listed)
        last = held[max(held)] if held else HeldOn()
        registry = registry_rows(session, sorted({*listed, *last.companies, *(a.row["company_uuid"] for a in answered)} - {None}))
    listed_rows = [r for u in listed for r in (*records.get(u, NO_RECORD).engagements, *records.get(u, NO_RECORD).contacts)]
    return EngagementFigures(
        year=year, version=path.version, target=path.target, targets=engagement_targets(dsn, year),
        list=[_company(e, registry[e.company_uuid], records.get(e.company_uuid, NO_RECORD), year) for e in entries if e.company_uuid in registry],
        engagements=[_engagement(a, registry, year) for a in answered],
        contacts=_counts([c for of_one in contacts.values() for c in of_one], year),
        emissions=None if held is None else _emissions(held, _transition_since(answered), path.target, registry, _simulated_transition(answered)),
        contacts_simulated=any(c.simulated for of_one in contacts.values() for c in of_one if c.kind != "other" and c.day.startswith(f"{year}-")),
        open=_unanswered(rows, answered) if year == today().year else 0,
        simulated=any(r.simulated for r in (*listed_rows, *(a.engagement for a in answered), *last.companies.values())))


def _unanswered(rows: list[dict], answered: list[_Answered]) -> int:
    """The engagements that are still open and have no answered contact in the year."""
    done = {a.row["engagement_id"] for a in answered}
    return sum(1 for r in rows if r["status"] in OPEN_ENGAGEMENT and r["engagement_id"] not in done)


def days_of(year: int, now: date) -> list[str]:
    """The last day of every month up to `now`, and `now` itself in the current year."""
    ends = [date(year, month, monthrange(year, month)[1]) for month in range(1, 13)]
    days = [d for d in ends if d <= now]
    if year == now.year and now not in days:
        days.append(now)
    return [d.isoformat() for d in days]


def _answered(session: Session, year: int, rows: list[dict], contacts: dict[str, list[Contact]]) -> list[_Answered]:
    """The engagements that count in `year`, the first answered first."""
    first = {r["engagement_id"]: state_in([c for c in contacts[r["engagement_id"]] if c.kind != "other"], year).engaged_on for r in rows}
    counted = sorted((r for r in rows if first[r["engagement_id"]]), key=lambda r: (first[r["engagement_id"]], r["engagement_id"]))
    if not counted:
        return []
    ids = [r["engagement_id"] for r in counted]
    objectives, names = objectives_of(session, ids), current_names(session)
    closed = {r["engagement_id"]: r["at"] for r in _rows(session, OF_THESE["closings"], ids=ids)}
    transitions, promises = (_rows(session, OF_THESE[kind], ids=ids) for kind in ("transitions", "promises"))
    logs = logs_of(session, counted)
    return [
        _Answered(r, _of_record(r, closed.get(r["engagement_id"]), names), first[r["engagement_id"]], objectives[r["engagement_id"]],
                  *([x for x in rows_of if x["engagement_id"] == r["engagement_id"]] for rows_of in (transitions, promises)),
                  logs[r["engagement_id"]])
        for r in counted]


def _of_record(row: dict, closed_at, names: dict[str, str]) -> Engagement:
    more = row["more"] or {}
    return engagement_of({
        **row, "theme_id": more.get("theme_id"), "purpose": more.get("purpose"), "closed_at": closed_at,
        "result": (more.get("result") or {}).get("result")}, names)


def _company(entry: Entry, registry: dict, record: CompanyRecord, year: int) -> FigureCompany:
    state = state_in(record.contacts, year)
    return FigureCompany(
        company_uuid=entry.company_uuid, name=registry["name"], themes=entry.themes, state=state.state, engaged_on=state.engaged_on,
        **_place(registry))


def _place(registry: dict | None) -> dict[str, str]:
    known = registry or {"sector": None, "country": None}
    return {"sector": sector_name(known["sector"]), "region": region_of(known["country"])}


def _engagement(a: _Answered, registry: dict[str, dict], year: int) -> FigureEngagement:
    more, last = a.row["more"] or {}, f"{year}-12-31"
    return FigureEngagement(
        engagement_id=a.engagement.engagement_id, company_uuid=a.row["company_uuid"], company=a.row["name"] or a.row["stored_name"],
        theme_id=a.engagement.theme_id, purpose=a.engagement.purpose, answered_on=a.on,
        step=step_on(last, a.engagement.step, a.transitions, a.promises) if a.engagement.purpose == "change" else None,
        escalation=[e for e in a.escalation if (e["at"] or "")[:10] <= last],
        result=result_in(CompanyRecord([a.engagement], [], a.objectives), year),
        joint=(more.get("joint") or {}).get("state"), simulated=a.engagement.simulated, **_place(registry.get(a.row["company_uuid"])))


def step_on(day: str, now: str, transitions: list[dict], promises: list[dict]) -> str:
    """The step at the end of `day`, by the days of the five steps that the engagement's own page shows. Without days, older
    data, it is the one of today."""
    days = {s["name"]: s["date"] for s in step_dates(now, transitions, [], promises) if s["date"]}
    if all(on <= day for on in days.values()):
        return now
    return next((name for name in reversed(STEPS) if days.get(name, "9") <= day), STEPS[0])


def _counts(contacts: list[Contact], year: int) -> ContactCounts:
    return ContactCounts(**{kind: contacts_in([c for c in contacts if c.kind == kind], year) for kind in ContactCounts.model_fields})


def _transition_since(answered: Iterable[_Answered]) -> dict[str, str]:
    """By company the first answer in the year on a Transition engagement."""
    since: dict[str, str] = {}
    for a in answered:  # the first answered first
        if a.engagement.theme_id == TRANSITION and a.row["company_uuid"]:
            since.setdefault(a.row["company_uuid"], a.on)
    return since


def _simulated_transition(answered: Iterable[_Answered]) -> set[str]:
    """The companies with a simulated Transition engagement in the year."""
    return {a.row["company_uuid"] for a in answered if a.engagement.theme_id == TRANSITION and a.row["company_uuid"] and a.engagement.simulated}


def _emissions(held: dict[str, HeldOn], since: dict[str, str], target: list[float] | None, registry: dict[str, dict],
               simulated_transition: set[str]) -> Emissions:
    """`held` by day, the oldest first; empty for a year that has not begun."""
    points = [
        CoveredPoint(date=day, covered_pct=_covered(on, {c for c, first in since.items() if first <= day}),
                       target_pct=target and target_on(target, date.fromisoformat(day)))
        for day, on in held.items()]
    last = held[max(held)] if held else HeldOn()
    with_value = {c: h for c, h in last.companies.items() if h.financed_t is not None and c in registry}
    total = sum(h.financed_t for h in with_value.values())
    companies = [
        EmissionsCompany(company_uuid=c, name=registry[c]["name"], held_eur=h.held_eur, financed_t=h.financed_t,
                         share_pct=_pct(h.financed_t, total) or 0, since=since.get(c), **_place(registry[c]))
        for c, h in with_value.items()]
    without = len(last.companies) - len(with_value)
    coverage = _pct(sum(h.held_eur for h in with_value.values()), sum(h.held_eur for h in last.companies.values()))
    return Emissions(
        as_of=last.as_of, coverage_pct=min(coverage, 99.9) if without and coverage is not None else coverage,
        total_t=total if with_value else None, without_value=without, points=points,
        simulated=any(h.simulated for h in with_value.values()) or bool(simulated_transition & since.keys() & with_value.keys()),
        companies=sorted(companies, key=lambda c: (-c.financed_t, c.name.lower(), c.company_uuid)))


def _covered(on: HeldOn, engaged: set[str]) -> float | None:
    values = {c: h.financed_t for c, h in on.companies.items() if h.financed_t is not None}
    return _pct(sum(t for c, t in values.items() if c in engaged), sum(values.values()))


def _pct(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None
