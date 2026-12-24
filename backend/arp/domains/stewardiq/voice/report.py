"""What the VOICE influence report says for a client (spec `voice-influence`, decision 19): the goals closed in a year at the
companies of its portfolios with level, class and sources, and the goals still open. A company that is not cleared for naming
stays without its name, the words of its goal and the words of its sources."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from typing import NamedTuple

from pydantic import BaseModel

from arp.db.session import transaction
from arp.domains.stewardiq.company_stewardship import _day
from arp.domains.stewardiq.desk.record import RESULT_OF_OBJECTIVE
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import INDIVIDUAL
from arp.domains.stewardiq.voice.goals import Goal
from arp.domains.stewardiq.voice.rule import CLUE_NAMES, _on
from arp.domains.stewardiq.voice.views import Criteria, VoiceGoal, goals_shown
from arp.domains.stewardiq.voice.words import REQUESTS, GoalType, Level, Role
from arp.domains.stewardiq.war_room import _rows


class ReportSource(BaseModel):
    shows: str
    source: str


class OpenReportGoal(BaseModel):
    engagement_id: str
    company: str  # as it may be shown
    named: bool
    goal: str
    goal_type: GoalType | None
    role: Role
    started_on: str | None
    started_with_engagement: bool = False  # the goal has no date of its own, this is the one of its engagement
    contacts: int  # the linked ones with a day and a kind
    escalated: bool


class ReportGoal(OpenReportGoal):
    closed_on: str
    result: str
    level: Level | None
    level_name: str | None
    voice_class: str | None
    criteria: Criteria
    sources: list[ReportSource]


class VoiceReport(BaseModel):
    goals: list[ReportGoal]
    open_goals: list[OpenReportGoal]
    unnamed: int  # companies of the closed goals that stand here without their name

    def named_engagements(self) -> set[str]:
        return {g.engagement_id for g in (*self.goals, *self.open_goals) if g.named}


class _Cleared(NamedTuple):
    """What a reader outside may learn about a company."""

    engagements: set[str]  # those whose company may be named
    sectors: dict[str, str | None]
    no_theme: str  # what engagements without a theme are called today


def voice_report(dsn: str, year: int, held: set[str], may_name: set[str]) -> VoiceReport:
    """`held` are the companies of the portfolios, `may_name` the engagements whose company may be named."""
    with transaction(dsn) as session:
        pairs = [(goal, shown) for goal, shown in goals_shown(session) if shown.company_uuid in held]
        sectors = _rows(session, "SELECT id, sector FROM companies WHERE id IN :ids", ids=sorted(held)) if held else []
        no_theme = current_names(session)[INDIVIDUAL]
    cleared = _Cleared(may_name, {str(r["id"]): r["sector"] for r in sectors}, no_theme)
    closed = [(goal, shown) for goal, shown in pairs if (shown.closed_on or "").startswith(f"{year}-")]
    still_open = [(goal, shown) for goal, shown in pairs if shown.open and (_started(goal)[0] or "") <= f"{year}-12-31"]
    return VoiceReport(
        goals=sorted((_closed(goal, shown, cleared) for goal, shown in closed), key=_place),
        open_goals=sorted((OpenReportGoal(**_told(goal, shown, cleared)) for goal, shown in still_open), key=_place),
        unnamed=len({shown.company_uuid for _, shown in closed if shown.engagement_id not in may_name}))


def _place(goal: OpenReportGoal) -> tuple:
    """By what the reader sees: a place among the names would give away how a company without its name is called."""
    return not goal.named, goal.company.lower(), goal.goal.lower(), goal.engagement_id


def _started(goal: Goal) -> tuple[str | None, bool]:
    """The day the goal started, else the one of its engagement, and whether it is that one. The rule never reads it."""
    own, of_engagement = _day(goal.row["started_at"]), _day(goal.engagement["started_at"])
    return own or of_engagement, not own and bool(of_engagement)


def _told(goal: Goal, shown: VoiceGoal, cleared: _Cleared) -> dict:
    named, sector = shown.engagement_id in cleared.engagements, cleared.sectors.get(shown.company_uuid)
    company, words = shown.company, shown.goal
    if not named:
        company = f"{sector} company" if sector else "A company"
        without_request = "Individual goal" if shown.theme == cleared.no_theme else f"Goal on {shown.theme}"
        words = REQUESTS[shown.request].text if shown.request else without_request
    started_on, with_engagement = _started(goal)
    return {
        "engagement_id": shown.engagement_id, "company": company, "named": named, "goal": words, "goal_type": shown.goal_type,
        "role": shown.role, "started_on": started_on, "started_with_engagement": with_engagement,
        "contacts": sum(bool(c.day and c.type) for c in goal.rows.in_use("contact")), "escalated": bool(goal.rows.in_use("escalation"))}


def _closed(goal: Goal, shown: VoiceGoal, cleared: _Cleared) -> ReportGoal:
    told = _told(goal, shown, cleared)
    return ReportGoal(
        **told, **shown.model_dump(include={"closed_on", "level", "level_name", "voice_class", "criteria"}),
        result=RESULT_OF_OBJECTIVE.get(goal.row["result"], "not_reached"), sources=list(_sources(goal, shown.criteria, told["named"])))


def _sources(goal: Goal, met: Criteria, named: bool) -> Iterator[ReportSource]:
    """What proves each criterion that is met, from the outcome on."""
    if met.outcome == "yes":
        yield ReportSource(shows="Change", source=_document(goal.facts.in_use("change"), named))
    if met.clues == "yes":
        clues = [name for name, clue in zip(CLUE_NAMES, goal.assessment.clues, strict=True) if clue.state == "yes"]
        yield ReportSource(shows="Clues", source=", ".join(clues))
    if met.obstacle == "yes":
        yield ReportSource(shows="Obstacle removed", source=_document(goal.facts.in_use("obstacle_removed"), named))
    if met.recognised == "yes":
        yield ReportSource(shows="Recognition", source=_document(goal.facts.in_use("recognition"), named))


def _document(record: dict, named: bool) -> str:
    """Kind and date; where the company is named also the words of the document and where it is found."""
    known = f"{record['document']}, {_on(date.fromisoformat(record['date']))}"
    if not named:
        return known
    quote = f", “{record['quote']}”" if record.get("quote") else ""
    return f"{known}{quote}, {record['source']}"
