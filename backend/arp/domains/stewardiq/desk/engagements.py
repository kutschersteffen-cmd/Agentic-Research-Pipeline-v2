"""The engagements as the desk shows them (spec `engagement-desk`, slice 2): the lists `Open` and `Closed` and the page of
one engagement. Read-only; what a person does to one is `engagement_actions.py` and `engagement_results.py`."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Literal, NamedTuple

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.domains.data_hub.public import HeldCompany, HeldOn
from arp.domains.stewardiq.company_stewardship import (
    EXAMPLE_SOURCES,
    OPEN_ENGAGEMENT,
    STEP_OF_STAGE,
    STEPS,
    _day,
    _is_active,
    _kind,
    commitment_status,
    is_answered,
    step_dates,
)
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.escalation import logs_of, top_stage
from arp.domains.stewardiq.desk.expectation_results import NotMet, not_met_by
from arp.domains.stewardiq.desk.expectations import Expectations
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.record import RESULT_OF_STATUS, best_result
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import INDIVIDUAL, theme_named, theme_of
from arp.domains.stewardiq.war_room import _rows
from arp.reporting.standard.company_stewardship import KINDS
from arp.schemas.engagement import Escalation, EscalationStage
from arp.storage.postgres_engagement_store import DESK_EVENT

WRITTEN_KINDS = ("letter", "email")

Purpose = Literal["change", "information"]
Result = Literal["reached", "partly", "not_reached", "finished"]
OurPart = Literal["company_confirms", "one_of_several", "not_known"]
ViewAnswer = Literal["no_change", "watching", "will_change"]


class Step(BaseModel):
    name: str
    date: str | None


class NextStep(BaseModel):
    text: str
    due: str | None = None


class DeskEngagement(BaseModel):
    engagement_id: str
    company_uuid: str | None  # null when the engagement belongs to no registry company
    company: str
    goal: str | None
    purpose: Purpose
    theme: str
    theme_id: str
    step: str | None  # null for an information talk, which has no steps
    steps: list[Step]
    next_step: NextStep | None
    lead: str | None
    result: Result | None
    our_part: OurPart | None
    closed_on: str | None
    escalation: list[Escalation]
    escalation_stage: EscalationStage
    no_reply_days: int | None
    simulated: bool


class GoalOut(BaseModel):
    objective_id: str
    description: str | None
    target_date: str | None
    measured_by: str | None


class Promise(BaseModel):
    commitment_id: str
    text: str
    made_at: str | None
    due: str | None
    status: Literal["open", "verified", "missed"]
    partly: bool  # verified, but only a part of it; the rest is a promise of its own
    evidence: str | None
    contact_id: str | None


class Happened(BaseModel):
    """One line of `What happened`. `kind` is that of the contact, or what a person did on the desk."""

    at: str | None
    kind: str
    title: str
    text: str | None
    by: str | None
    contact_id: str | None


class OpenQuestion(BaseModel):
    question: str
    asked_on: str | None


class Investor(BaseModel):
    name: str
    role: Literal["lead", "supports"]


class LegalCheck(BaseModel):
    checked_by: str
    checked_on: str
    note: str


class Joint(BaseModel):
    state: Literal["waiting", "active"]
    investors: list[Investor]
    our_role: Literal["lead", "supports"]
    our_part: str | None
    check: LegalCheck | None


class InvestmentView(BaseModel):
    to: str
    question: str
    asked_at: str
    asked_by: str
    answer: ViewAnswer | None = None
    text: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None


class EngagementPage(DeskEngagement):
    company_id: str  # of the engagement store; the case study is found by it
    question: str | None  # of an information talk
    objective: GoalOut | None
    promises: list[Promise]
    events: list[Happened]  # newest first
    open_questions: list[OpenQuestion]  # asked in earlier contacts and never answered
    not_met: list[NotMet]  # expectations of the theme this company does not meet, for `Prepare`
    joint: Joint | None
    investment_view: InvestmentView | None
    held_eur: float | None
    portfolios: int | None


class EngagementsOut(BaseModel):
    engagements: list[DeskEngagement]


def today() -> date:
    return datetime.now(UTC).date()


# The registry company of an engagement, as in `record._ENGAGEMENTS`, read from the other side.
ENGAGEMENTS = """
    SELECT e.engagement_id, e.company_id, e.source, e.theme, e.fir_theme, e.status, e.milestone_stage, e.escalation_stage, e.started_at, e.lead_engager,
           e.planned_meeting_date, e.interaction_class, e.rationale, e.collaboration_mode, e.coalition_name, e.coalition_role,
           e.extension_metadata AS more, s.name AS stored_name, c.id AS company_uuid, c.name AS name
    FROM stw_engagements e JOIN stw_companies s ON s.company_id = e.company_id
    LEFT JOIN LATERAL (
        SELECT company_id FROM company_identifiers
        WHERE scheme = 'ISIN' AND valid_to IS NULL AND 'isin_' || value = e.company_id ORDER BY company_id LIMIT 1
    ) i ON true
    LEFT JOIN companies c ON c.id = COALESCE(e.company_uuid, s.company_uuid, i.company_id)"""
OF_THESE = {
    "objectives": """
        SELECT objective_id, engagement_id, description, target_date, proof_statement, status, objective_status, result,
               started_at, closed_at
        FROM stw_objectives WHERE engagement_id IN :ids ORDER BY started_at NULLS LAST, objective_id""",
    "transitions": """
        SELECT engagement_id, stage, changed_at FROM stw_transitions
        WHERE kind = 'milestone' AND engagement_id IN :ids ORDER BY changed_at NULLS LAST, transition_id""",
    "contacts": """
        SELECT activity_id, engagement_id, source, occurred_at, type, activity_type, summary, logged_by,
               extension_metadata -> 'contact' AS contact
        FROM stw_activities WHERE engagement_id IN :ids ORDER BY occurred_at DESC NULLS LAST, activity_id DESC""",
    "promises": """
        SELECT commitment_id, engagement_id, text, made_at, target_date, status, evidence, source_activity_id
        FROM stw_commitments WHERE engagement_id IN :ids ORDER BY made_at NULLS LAST, commitment_id""",
    "closings": """
        SELECT detail ->> 'issue_id' AS engagement_id, MAX(at) AS at FROM stw_events
        WHERE event_type = 'issue_status_changed' AND detail ->> 'status' IN ('resolved', 'closed')
          AND detail ->> 'issue_id' IN :ids GROUP BY 1""",
}


class OpenEngagement(DeskEngagement):
    """An open engagement with what may wait for a person."""

    promises: list[Promise]
    joint: Joint | None
    planned_meeting: str | None
    goal_due: str | None
    last_contact: str | None
    moved_on: str  # the day of the newest contact or step, else of the start


def engagement_list(dsn: str, is_open: bool) -> EngagementsOut:
    """Open ones with the earliest due step first, closed ones with the newest closing first."""
    state = "e.status IN :open" if is_open else "(e.status IS NULL OR e.status NOT IN :open)"
    with transaction(dsn) as session:
        rows = _rows(session, f"{ENGAGEMENTS} WHERE {state}", open=OPEN_ENGAGEMENT)
        found, words = _children(session, rows), _words(session)
    out = sorted((DeskEngagement(**_shown(r, found[r["engagement_id"]], words)) for r in rows), key=lambda e: (e.company.lower(), e.engagement_id))
    if is_open:
        out.sort(key=lambda e: (e.next_step and e.next_step.due) or "9999")
    else:
        out.sort(key=lambda e: e.closed_on or "", reverse=True)
    return EngagementsOut(engagements=out)


def open_engagements(session: Session) -> list[OpenEngagement]:
    rows = _rows(session, f"{ENGAGEMENTS} WHERE e.status IN :open ORDER BY e.engagement_id", open=OPEN_ENGAGEMENT)
    found, words = _children(session, rows), _words(session)
    return [_open(r, found[r["engagement_id"]], words) for r in rows]


def _open(e: dict, found: dict[str, list[dict]], words: _Words) -> OpenEngagement:
    shown = _shown(e, found, words)
    goal = goal_of(found["objectives"], None, True)
    contacts = [_day(c["occurred_at"]) for c in found["contacts"] if c["occurred_at"]]  # newest first
    return OpenEngagement(
        **shown, joint=(e["more"] or {}).get("joint"), planned_meeting=_day(e["planned_meeting_date"]),
        promises=[_promise(p, []) for p in found["promises"]], goal_due=goal and _day(goal["target_date"]),
        last_contact=contacts[0] if contacts else None,
        moved_on=max(filter(None, [*contacts[:1], *(s["date"] for s in shown["steps"]), _day(e["started_at"])]), default=today().isoformat()))


class Topic(NamedTuple):
    """An open engagement of a company with the rows its page is made from (spec `company-360`, decision 4)."""

    row: dict  # of `ENGAGEMENTS`
    shown: DeskEngagement
    found: dict[str, list[dict]]  # per name of `OF_THESE`, and `escalation`: the log


def topics_of(session: Session, company_uuid: str) -> list[Topic]:
    """The open engagements of a registry company, oldest first."""
    return topics_of_many(session, [company_uuid]).get(company_uuid, [])


def topics_of_many(session: Session, company_uuids: list[str]) -> dict[str, list[Topic]]:
    """`topics_of` for many companies with the same few queries; a company without an open engagement is left out."""
    if not company_uuids:
        return {}
    rows = _rows(session, f"{ENGAGEMENTS} WHERE c.id IN :c AND e.status IN :open ORDER BY e.started_at NULLS LAST, e.engagement_id",
                 c=list(company_uuids), open=OPEN_ENGAGEMENT)
    found, words, out = _children(session, rows), _words(session), defaultdict(list)
    for r in rows:
        out[str(r["company_uuid"])].append(Topic(r, DeskEngagement(**_shown(r, found[r["engagement_id"]], words)), found[r["engagement_id"]]))
    return dict(out)


def _children(session: Session, engagements: list[dict]) -> dict[str, dict[str, list[dict]]]:
    """Per engagement its rows of `OF_THESE`; one query each, however many engagements."""
    found: dict[str, dict[str, list[dict]]] = defaultdict(lambda: {name: [] for name in (*OF_THESE, "escalation")})
    ids = [e["engagement_id"] for e in engagements]
    closed = [e["engagement_id"] for e in engagements if e["status"] not in OPEN_ENGAGEMENT]
    for name, sql in OF_THESE.items():
        wanted = closed if name == "closings" else ids  # an open one may have been closed before; that is over
        for row in _rows(session, sql, ids=wanted) if wanted else ():
            found[row["engagement_id"]][name].append(row)
    for engagement_id, log in logs_of(session, engagements).items():
        found[engagement_id]["escalation"] = log
    return found


def goal_of(objectives: list[dict], result: dict | None, is_open: bool) -> dict | None:
    """The oldest active objective; of a closed engagement the oldest one its closing ended, else its oldest."""
    if is_open:
        return next((o for o in objectives if _is_active(o)), None)
    ended = (result or {}).get("objective_ids") or []
    return next((o for o in objectives if o["objective_id"] in ended), objectives[0] if objectives else None)


def _result(result: dict | None, objectives: list[dict], status: str | None) -> str:
    """How a closed engagement ended: what the desk stored, else the best result of its objectives, else its status."""
    if result:
        return result["result"]
    return best_result(o["result"] for o in objectives) or RESULT_OF_STATUS.get(status or "", "not_reached")


def no_reply_days(contacts: list[dict], wait_until: str | None, on: date, after_days: int) -> int | None:
    """Days since our newest letter or e-mail when it has waited `after_days` or longer without an answer.
    `contacts` come newest first."""
    counted = [c for c in contacts if c["occurred_at"] and _kind(c["activity_type"], c["type"]) != "other"]
    newest = [c for c in counted if _day(c["occurred_at"]) == _day(counted[0]["occurred_at"])]
    if not newest or any(is_answered(_kind(c["activity_type"], c["type"]), c["contact"]) for c in newest) or (wait_until and on.isoformat() < wait_until):
        return None
    if any(_kind(c["activity_type"], c["type"]) not in WRITTEN_KINDS for c in newest):
        return None
    days = (on - date.fromisoformat(_day(newest[0]["occurred_at"]))).days
    return days if days >= after_days else None


class _Words(NamedTuple):
    """What a person sets for all engagements."""

    theme_names: dict[str, str]
    no_reply_after: int


def _words(session: Session) -> _Words:
    return _Words(current_names(session), desk_settings(session).no_reply_days)


def _shown(e: dict, found: dict[str, list[dict]], words: _Words) -> dict:
    """The fields of `DeskEngagement`."""
    more, is_open = e["more"] or {}, e["status"] in OPEN_ENGAGEMENT
    result = more.get("result")
    purpose = more.get("purpose") or "change"
    theme_id = theme_of(more.get("theme_id"), e["theme"], e["fir_theme"], words.theme_names)
    step = STEP_OF_STAGE.get(e["milestone_stage"], STEPS[0]) if purpose == "change" else None
    goal = goal_of(found["objectives"], result, is_open)
    return {
        "engagement_id": e["engagement_id"], "company_uuid": e["company_uuid"], "company": e["name"] or e["stored_name"],
        "goal": goal and goal["description"], "purpose": purpose, "theme": words.theme_names[theme_id], "theme_id": theme_id,
        "step": step, "steps": step_dates(step, found["transitions"], found["objectives"], found["promises"]) if step else [],
        "next_step": more.get("next_step"), "lead": e["lead_engager"],
        "result": None if is_open else _result(result, found["objectives"], e["status"]),
        "our_part": None if is_open or not result else result["our_part"],
        "closed_on": None if is_open or not found["closings"] else _day(found["closings"][0]["at"]),
        "escalation": found["escalation"], "escalation_stage": top_stage(e["escalation_stage"], *(x["step"] for x in found["escalation"])),
        "no_reply_days": no_reply_days(found["contacts"], more.get("wait_until"), today(), words.no_reply_after) if is_open else None,
        "simulated": any(row["source"] in EXAMPLE_SOURCES for row in (e, *found["contacts"])),
    }


def engagement_page(dsn: str, engagement_id: str, held: HeldOn | None) -> EngagementPage:
    """`held` is None for a user who may not see holdings."""
    expectations = Expectations(dsn).all()
    with transaction(dsn) as session:
        rows = _rows(session, f"{ENGAGEMENTS} WHERE e.engagement_id = :id", id=engagement_id)
        if not rows:
            raise DeskError(404, "Engagement not found")
        found = _children(session, rows)[engagement_id]
        done = _rows(session, """
            SELECT at, detail FROM stw_events WHERE company_id = :c AND event_type = :desk AND detail ->> 'issue_id' = :id
            ORDER BY event_id DESC""", c=rows[0]["company_id"], desk=DESK_EVENT, id=engagement_id)
        row = _shown(rows[0], found, _words(session))
        not_met = not_met_by(session, expectations, row["company_uuid"], row["theme_id"]) if row["company_uuid"] else []
    more = rows[0]["more"] or {}
    goal = goal_of(found["objectives"], more.get("result"), rows[0]["status"] in OPEN_ENGAGEMENT)
    mine = held.companies.get(row["company_uuid"], HeldCompany()) if held and row["company_uuid"] else None
    return EngagementPage(
        **row, company_id=rows[0]["company_id"], question=more.get("question"),
        objective=goal and GoalOut(objective_id=goal["objective_id"], description=goal["description"],
                                   target_date=_day(goal["target_date"]), measured_by=goal["proof_statement"]),
        promises=[_promise(p, more.get("partly_kept") or []) for p in found["promises"]], events=_events(found["contacts"], done),
        open_questions=[
            OpenQuestion(question=p["question"], asked_on=_day(c["occurred_at"]))
            for c in found["contacts"] for p in (c["contact"] or {}).get("points") or [] if not p.get("answer")],
        not_met=not_met, joint=more.get("joint"), investment_view=more.get("investment_view"),
        held_eur=mine.held_eur if mine else None, portfolios=mine.portfolios if mine else None)


def _promise(p: dict, partly_kept: list[str]) -> Promise:
    status = commitment_status(p["status"])
    return Promise(commitment_id=p["commitment_id"], text=p["text"], made_at=_day(p["made_at"]), due=_day(p["target_date"]),
                   status=status, partly=p["commitment_id"] in partly_kept, evidence=p["evidence"], contact_id=p["source_activity_id"])


def _events(contacts: list[dict], done: list[dict]) -> list[Happened]:
    """Contacts and desk actions, newest first; on one day the actions stand above the contacts and the start below them."""
    lines = [Happened(at=_day(d["at"]), contact_id=None, **{k: d["detail"].get(k) for k in ("kind", "title", "text", "by")}) for d in done]
    for c in contacts:
        kind = _kind(c["activity_type"], c["type"])
        title = (c["contact"] or {}).get("title")
        lines.append(Happened(at=_day(c["occurred_at"]), kind=kind, title=title or KINDS[kind], text=c["summary"],
                              by=c["logged_by"], contact_id=c["activity_id"]))
    return sorted(lines, key=lambda line: (line.at or "", line.kind != "started"), reverse=True)


def company_uuid_of(session: Session, engagement_id: str) -> str | None:
    return _rows(session, f"{ENGAGEMENTS} WHERE e.engagement_id = :id", id=engagement_id)[0]["company_uuid"]


def open_on_theme(session: Session, company_uuid: str, theme_id: str) -> str | None:
    """The open engagement of a registry company on a theme. `individual` is also the place for everything unknown, so
    that one is found by its stored id only."""
    rows = _rows(session, f"{ENGAGEMENTS} WHERE c.id = :c AND e.status IN :open ORDER BY e.started_at, e.engagement_id",
                 c=company_uuid, open=OPEN_ENGAGEMENT)
    names = current_names(session)
    for r in rows:
        stored = (r["more"] or {}).get("theme_id")
        if theme_id == (stored if theme_id == INDIVIDUAL else theme_of(stored, r["theme"], r["fir_theme"], names)):
            return r["engagement_id"]
    return None


def open_on_named_theme(session: Session, company_uuid: str, theme: str) -> str | None:
    """As `open_on_theme`, for a theme written as text; None when the text names none of the desk's themes."""
    theme_id = theme_named(theme, current_names(session))
    return open_on_theme(session, company_uuid, theme_id) if theme_id else None
