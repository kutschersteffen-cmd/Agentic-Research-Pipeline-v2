"""What happened with a company in a year, from the stored engagements and contacts (spec `engagement-desk`, decision 4):
the one rule for `engaged`, the number of contacts, the furthest stage and the result at year end. Read-only, and read
for many companies at once."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import NamedTuple

from sqlalchemy.orm import Session

from arp.domains.stewardiq.company_stewardship import (
    ANSWERED_KINDS,
    EXAMPLE_SOURCES,
    OPEN_ENGAGEMENT,
    STEP_OF_STAGE,
    STEPS,
    _day,
    _kind,
)
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import theme_of
from arp.domains.stewardiq.war_room import _rows

RESULTS = ("reached", "partly", "not_reached", "still_open", "information", "no_goal")  # the first that applies is shown
RESULT_OF_OBJECTIVE = {"achieved": "reached", "partially_achieved": "partly"}  # every other stored result: not reached
RESULT_OF_STATUS = {"resolved": "reached", "closed": "not_reached"}


class Contact(NamedTuple):
    engagement_id: str
    day: str
    kind: str
    answered: bool
    shared_id: str | None  # the same for one letter or meeting stored once per theme
    simulated: bool


class Objective(NamedTuple):
    engagement_id: str
    started_on: str | None
    closed_on: str | None
    result: str | None


class Engagement(NamedTuple):
    engagement_id: str
    theme_id: str
    status: str
    step: str
    purpose: str  # `change` or `information`
    started_on: str | None
    closed_on: str | None
    simulated: bool
    result: str | None = None  # set by the desk when it was closed there


class CompanyRecord(NamedTuple):
    engagements: list[Engagement]
    contacts: list[Contact]  # oldest first; kinds that count nowhere are left out
    objectives: list[Objective]


NO_RECORD = CompanyRecord([], [], [])


class YearState(NamedTuple):
    state: str  # `engaged`, `written` or `none`
    engaged_on: str | None = None
    engaged_kind: str | None = None


def state_in(contacts: list[Contact], year: int) -> YearState:
    in_year = _in_year(contacts, year)
    first = next((c for c in in_year if c.answered), None)
    if first:
        return YearState("engaged", first.day, first.kind)
    return YearState("written" if in_year else "none")


def contacts_in(contacts: list[Contact], year: int) -> int:
    """One contact stored once per theme counts once."""
    in_year = _in_year(contacts, year)
    return len({c.shared_id for c in in_year if c.shared_id}) + sum(1 for c in in_year if not c.shared_id)


def _in_year(contacts: list[Contact], year: int) -> list[Contact]:
    return [c for c in contacts if c.day.startswith(f"{year}-")]


def stage_of(engagements: list[Engagement]) -> str | None:
    """The furthest step of the open engagements."""
    return max((e.step for e in engagements if e.status in OPEN_ENGAGEMENT and e.purpose == "change"), key=STEPS.index, default=None)


def result_in(record: CompanyRecord, year: int) -> str | None:
    """The result at the end of `year`; later closings do not count. None without an engagement in that year."""
    first, last = f"{year}-01-01", f"{year}-12-31"
    found = set()
    for e in record.engagements:
        if (e.started_on or "") <= last and not (e.closed_on and e.closed_on < first):
            goals = [o for o in record.objectives if o.engagement_id == e.engagement_id
                     and (o.started_on or "") <= last and not (o.closed_on and o.closed_on < first)]
            found.add(_result(e, goals, last))
    return next((r for r in RESULTS if r in found), None)


def best_result(stored: Iterable[str | None]) -> str | None:
    """The best of the results stored on ended objectives, in the words of the desk."""
    return min((RESULT_OF_OBJECTIVE.get(r, "not_reached") for r in stored if r), key=RESULTS.index, default=None)


def _result(engagement: Engagement, goals: list[Objective], last: str) -> str | None:
    """`goals` are the objectives that were open at some time of the year ending on `last`."""
    if engagement.purpose == "information":
        return "information"
    if best := best_result(o.result for o in goals if o.closed_on and o.closed_on <= last):
        return best
    if engagement.closed_on and engagement.closed_on <= last:
        return engagement.result or RESULT_OF_STATUS[engagement.status]
    if engagement.status not in OPEN_ENGAGEMENT and not engagement.closed_on:
        return None  # older data: closed, nobody knows when
    return "still_open" if goals else "no_goal"


# An engagement belongs to a registry company as in `war_room._Issuer`: by its own link, or through a stewardship company
# that is linked or named after one of the company's ISINs.
_ENGAGEMENTS = """
    WITH stw AS (
        SELECT company_uuid AS registry_id, company_id FROM stw_companies WHERE company_uuid IN :companies
        UNION
        SELECT i.company_id, s.company_id FROM company_identifiers i JOIN stw_companies s ON s.company_id = 'isin_' || i.value
        WHERE i.scheme = 'ISIN' AND i.valid_to IS NULL AND i.company_id IN :companies
    ), owned AS (
        SELECT company_uuid AS registry_id, engagement_id FROM stw_engagements WHERE company_uuid IN :companies
        UNION
        SELECT stw.registry_id, e.engagement_id FROM stw JOIN stw_engagements e ON e.company_id = stw.company_id
    ), closed AS (
        SELECT detail ->> 'issue_id' AS engagement_id, MAX(at) AS at FROM stw_events
        WHERE event_type = 'issue_status_changed' AND detail ->> 'status' IN ('resolved', 'closed') GROUP BY 1
    )
    SELECT o.registry_id, e.engagement_id, e.theme, e.fir_theme, e.status, e.milestone_stage, e.started_at, e.source,
           e.extension_metadata ->> 'theme_id' AS theme_id, e.extension_metadata ->> 'purpose' AS purpose,
           e.extension_metadata -> 'result' ->> 'result' AS result, closed.at AS closed_at
    FROM owned o JOIN stw_engagements e USING (engagement_id) LEFT JOIN closed USING (engagement_id)
    ORDER BY e.started_at NULLS LAST, e.engagement_id"""
_CONTACTS = """
    SELECT engagement_id, occurred_at, type, activity_type, source, extension_metadata -> 'contact' ->> 'answered' AS answered,
           extension_metadata -> 'contact' ->> 'shared_id' AS shared_id
    FROM stw_activities WHERE engagement_id IN :engagements AND occurred_at IS NOT NULL ORDER BY occurred_at, activity_id"""
_OBJECTIVES = """
    SELECT engagement_id, started_at, closed_at, result FROM stw_objectives WHERE engagement_id IN :engagements"""


def records_of(session: Session, companies: list[str]) -> dict[str, CompanyRecord]:
    """The record of each registry company that has an engagement; four queries, however many companies."""
    rows = _rows(session, _ENGAGEMENTS, companies=companies) if companies else []
    if not rows:
        return {}
    ids = sorted({r["engagement_id"] for r in rows})
    contacts, objectives = contacts_of(session, ids), objectives_of(session, ids)
    owned, names = defaultdict(list), current_names(session)
    for r in rows:
        owned[r["registry_id"]].append(engagement_of(r, names))
    return {
        registry_id: CompanyRecord(
            engagements,
            sorted((c for e in engagements for c in contacts[e.engagement_id] if c.kind != "other"), key=lambda c: c.day),
            [o for e in engagements for o in objectives[e.engagement_id]])
        for registry_id, engagements in owned.items()}


def contacts_of(session: Session, engagements: list[str]) -> dict[str, list[Contact]]:
    """By engagement, oldest first, with the kind `other`, which counts nowhere."""
    found = defaultdict(list)
    for r in _rows(session, _CONTACTS, engagements=engagements) if engagements else ():
        found[r["engagement_id"]].append(_contact(r))
    return found


def objectives_of(session: Session, engagements: list[str]) -> dict[str, list[Objective]]:
    found = defaultdict(list)
    for r in _rows(session, _OBJECTIVES, engagements=engagements) if engagements else ():
        found[r["engagement_id"]].append(Objective(r["engagement_id"], _day(r["started_at"]), _day(r["closed_at"]), r["result"]))
    return found


def _contact(row: dict) -> Contact:
    kind = _kind(row["activity_type"], row["type"])
    return Contact(row["engagement_id"], _day(row["occurred_at"]), kind, kind in ANSWERED_KINDS or row["answered"] == "true",
                   row["shared_id"], row["source"] in EXAMPLE_SOURCES)


def engagement_of(row: dict, names: dict[str, str]) -> Engagement:
    is_open = row["status"] in OPEN_ENGAGEMENT
    return Engagement(
        row["engagement_id"], theme_of(row["theme_id"], row["theme"], row["fir_theme"], names), row["status"],
        STEP_OF_STAGE.get(row["milestone_stage"], STEPS[0]), row["purpose"] or "change", _day(row["started_at"]),
        None if is_open else _day(row["closed_at"]), row["source"] in EXAMPLE_SOURCES, row["result"])
