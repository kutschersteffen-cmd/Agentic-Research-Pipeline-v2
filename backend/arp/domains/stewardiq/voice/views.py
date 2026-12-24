"""What the VOICE page shows (spec `voice-influence`, decisions 15, 16 and 21): all goals with level and class, one goal with
its tests and records, and the CSV of the list."""

from __future__ import annotations

import csv
import io

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.core.csv_safe import csv_row
from arp.db.session import transaction
from arp.domains.stewardiq.company_stewardship import EXAMPLE_SOURCES, _day
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import theme_of
from arp.domains.stewardiq.voice import rule
from arp.domains.stewardiq.voice.facts import Excluded
from arp.domains.stewardiq.voice.goals import Goal, LinkRow, read_goals
from arp.domains.stewardiq.voice.words import LEVEL_NAMES, REQUESTS, ROLE_NAMES, GoalType, Level, RequestKey, Role

CSV_HEADER = ("Company", "Goal", "Theme", "Goal type", "Role", "Level", "Class", "Request", "Follow-up", "Outcome", "Clues", "Obstacle",
              "Recognised", "Missing", "Open")


class Criteria(BaseModel):
    request: rule.State
    follow_up: rule.State
    outcome: rule.State
    clues: rule.State
    obstacle: rule.State
    recognised: rule.State


class VoiceGoal(BaseModel):
    objective_id: str
    engagement_id: str
    company_uuid: str | None
    company: str
    goal: str
    theme: str
    request: RequestKey | None
    goal_type: GoalType | None
    role: Role
    open: bool
    closed_on: str | None
    level: Level | None  # at least this one; null when level 1 is not certain
    level_name: str | None
    voice_class: str | None
    criteria: Criteria
    missing: str | None
    reportable: bool
    simulated: bool


class VoiceTest(BaseModel):
    id: str
    name: str
    criterion: str
    state: rule.State
    text: str


class VoiceClue(BaseModel):
    id: int
    name: str
    state: rule.State
    text: str


class VoiceRecord(BaseModel, extra="allow"):
    """The fields of its kind (decision 7) beside these."""

    id: str
    kind: str
    by: str
    at: str
    excluded: Excluded | None


class VoiceDetail(VoiceGoal):
    version: int
    tests: list[VoiceTest]
    clues: list[VoiceClue]
    records: list[VoiceRecord]
    linked: list[LinkRow]
    not_linked: list[LinkRow]


class RequestOut(BaseModel):
    key: RequestKey
    text: str
    goal_type: GoalType


class RuleLimits(BaseModel):
    clues_needed: int = rule.CLUES_NEEDED
    company_clues_needed: int = rule.COMPANY_CLUES_NEEDED
    min_days: int = rule.MIN_DAYS
    max_days: int = rule.MAX_DAYS


class VoiceOut(BaseModel):
    goals: list[VoiceGoal]
    requests: list[RequestOut] = [RequestOut(key=key, text=r.text, goal_type=r.goal_type) for key, r in REQUESTS.items()]
    rule: RuleLimits = RuleLimits()


def voice_goals(session: Session) -> list[VoiceGoal]:
    """Every goal, by company and goal."""
    return [shown for _, shown in goals_shown(session)]


def goals_shown(session: Session) -> list[tuple[Goal, VoiceGoal]]:
    """Every goal with what the page shows of it, by company and goal."""
    names = current_names(session)
    pairs = [(g, VoiceGoal(**_shown(g, names))) for g in read_goals(session)]
    return sorted(pairs, key=lambda pair: (pair[1].company.lower(), pair[1].goal.lower(), pair[1].objective_id))


def voice_list(dsn: str) -> VoiceOut:
    with transaction(dsn) as session:
        return VoiceOut(goals=voice_goals(session))


def voice_detail(session: Session, objective_id: str) -> VoiceDetail:
    goal = next(iter(read_goals(session, objective_id)), None)
    if goal is None:
        raise DeskError(404, "Goal not found")
    criterion_of = {test: name for name, tests in reversed(rule.CRITERIA.items()) for test in tests}  # 4.1 goes to `clues`
    return VoiceDetail(
        **_shown(goal, current_names(session)), version=goal.facts.version,
        tests=[VoiceTest(id=i, name=rule.TESTS[i].name, criterion=criterion_of[i], state=t.state, text=t.text)
               for i, t in goal.assessment.tests.items()],
        clues=[VoiceClue(id=n, name=name, state=c.state, text=c.text)
               for n, (name, c) in enumerate(zip(rule.CLUE_NAMES, goal.assessment.clues, strict=True), 1)],
        records=[VoiceRecord(**r) for r in goal.facts.records], linked=goal.rows.linked, not_linked=goal.rows.not_linked)


def _shown(goal: Goal, theme_names: dict[str, str]) -> dict:
    e, result = goal.engagement, goal.assessment
    request = goal.facts.in_use("request")
    key = request and request["request"]
    theme_id = theme_of((e["more"] or {}).get("theme_id"), e["theme"], e["fir_theme"], theme_names)
    return {
        "objective_id": goal.row["objective_id"], "engagement_id": e["engagement_id"], "company_uuid": e["company_uuid"],
        "company": e["name"] or e["stored_name"], "goal": goal.row["description"] or "", "theme": theme_names[theme_id],
        "request": key, "goal_type": REQUESTS[key].goal_type if key else None, "role": goal.role, "open": goal.active,
        "closed_on": None if goal.active else _day(goal.row["closed_at"]), "level": result.level,
        "level_name": result.level and LEVEL_NAMES[result.level], "voice_class": result.voice_class, "criteria": result.criteria,
        "missing": result.missing, "reportable": not goal.active, "simulated": e["source"] in EXAMPLE_SOURCES}


def voice_csv(goals: list[VoiceGoal]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for g in goals:
        criteria = [state.replace("_", " ") for state in g.criteria.model_dump().values()]
        writer.writerow(csv_row([
            g.company, g.goal, g.theme, g.goal_type, ROLE_NAMES[g.role], g.level_name, g.voice_class, *criteria, g.missing,
            "yes" if g.open else "no"]))
    return out.getvalue()
