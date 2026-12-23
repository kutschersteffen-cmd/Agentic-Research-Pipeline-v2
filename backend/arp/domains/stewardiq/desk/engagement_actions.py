"""What a person does to an open engagement on the desk (spec `engagement-desk`, slice 2): start it, change its goal, wait,
escalate, act jointly, ask the investment team, hand it over. Checking a promise, closing and reopening are
`engagement_results.py`. Every action runs under the store's lock of the company and is kept under `What happened`."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Annotated, Literal, NamedTuple

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy.orm import Session

from arp.db.postgres_models import StwEngagementModel
from arp.db.session import transaction
from arp.domains.stewardiq.company_stewardship import OPEN_ENGAGEMENT, _day, _is_active
from arp.domains.stewardiq.desk import lists
from arp.domains.stewardiq.desk.engagements import (
    EscalationStep,
    Investor,
    LegalCheck,
    Purpose,
    ViewAnswer,
    company_uuid_of,
    open_on_theme,
    today,
)
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import THEMES, ThemeId
from arp.domains.stewardiq.war_room import _rows, stewardship_company_id
from arp.schemas.common import now_iso
from arp.schemas.engagement import ESCALATION_ORDER, OLD_STAGES, EscalationStage, Objective, ObjectiveType, TriggerSource
from arp.storage.postgres_engagement_store import PostgresEngagementStore

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
OptionalText = Annotated[str | None, AfterValidator(lambda text: (text or "").strip() or None)]

ESCALATION_STEPS: dict[str, str] = {
    "letter_to_chair": "Letter to the chair",
    "call_with_pm": "Call together with the portfolio manager",
    "join_investors": "Join other investors",
    "recommend_vote_against": "Recommend a vote against",
    "propose_reduce": "Propose to reduce or sell",
}
_LADDER = list(ESCALATION_STEPS)
_STAGE_OF_STEP = {"letter_to_chair": EscalationStage.ESCALATION_TO_CHAIR, "recommend_vote_against": EscalationStage.VOTE_AGAINST_MANAGEMENT}
VIEW_ANSWERS: dict[str, str] = {
    "no_change": "No change", "watching": "It matters, I am watching it", "will_change": "I will change the position"}
_ALONE = {"collaboration_mode": "Individual", "coalition_name": None, "coalition_role": "N/A (Individual)"}


class StartIn(BaseModel):
    company_uuid: uuid.UUID
    purpose: Purpose
    theme_id: ThemeId
    lead: Text
    goal: OptionalText = None
    measured_by: OptionalText = None
    until: date | None = None
    question: OptionalText = None

    @model_validator(mode="after")
    def _complete(self) -> StartIn:
        if self.purpose == "change" and not (self.goal and self.until):
            raise ValueError("An engagement needs a goal and a date.")
        if self.purpose == "information" and not self.question:
            raise ValueError("An information talk needs a question.")
        return self


class GoalIn(BaseModel):
    goal: Text
    until: date
    measured_by: OptionalText = None
    lead: OptionalText = None
    reason: OptionalText = None


class WaitIn(BaseModel):
    days: Annotated[int, Field(ge=1, le=365)] = 30


class EscalateIn(BaseModel):
    step: EscalationStep
    reason: Text
    agreed_with: OptionalText = None
    next_step: OptionalText = None
    next_step_due: date | None = None


class InvestorIn(Investor):
    name: Text


class JointIn(BaseModel):
    investors: Annotated[list[InvestorIn], Field(min_length=1)]
    our_role: Literal["lead", "supports"]
    our_part: OptionalText = None

    @model_validator(mode="after")
    def _one_lead(self) -> JointIn:
        if [i.role for i in self.investors].count("lead") + (self.our_role == "lead") != 1:
            raise ValueError("Exactly one investor leads.")
        return self


class JointCheckIn(BaseModel):
    checked_by: Text
    checked_on: date
    note: Text

    @model_validator(mode="after")
    def _not_in_the_future(self) -> JointCheckIn:
        if self.checked_on > today():
            raise ValueError("The date of a check cannot be in the future.")
        return self


class AskViewIn(BaseModel):
    to: Text
    question: Text


class AnswerViewIn(BaseModel):
    answer: ViewAnswer
    text: OptionalText = None


class HandOverIn(BaseModel):
    lead: Text
    note: OptionalText = None


class AlreadyOpen(DeskError):
    """The company has an open engagement on this theme; the page links it."""

    def __init__(self, theme: str, engagement_id: str) -> None:
        super().__init__(409, f"There is already an open engagement on {theme}.")
        self.engagement_id = engagement_id


class Editing:
    """One engagement inside the lock of its company."""

    def __init__(self, store: PostgresEngagementStore, session: Session, engagement_id: str, by: str) -> None:
        self.store, self.session, self.by = store, session, by
        self.row = row = session.get(StwEngagementModel, engagement_id)
        self.ids = (row.company_id, row.engagement_id)

    @property
    def details(self) -> dict:
        return self.row.extension_metadata or {}

    def set_details(self, **values) -> None:
        """Values without a column of their own; None takes one away."""
        merged = {**self.details, **values}
        self.row.extension_metadata = {k: v for k, v in merged.items() if v is not None}

    def log(self, kind: str, title: str, *texts: str | None) -> None:
        text = " ".join(t if t.endswith((".", "!", "?")) else f"{t}." for t in texts if t)
        self.store.log_desk_event(*self.ids, kind=kind, title=title, text=text or None, by=self.by)

    def active_objectives(self) -> list[Objective]:
        """Oldest first; the first one is the goal."""
        rows = _rows(self.session, """
            SELECT objective_id, status, objective_status, result, closed_at FROM stw_objectives
            WHERE engagement_id = :e ORDER BY started_at NULLS LAST, objective_id""", e=self.row.engagement_id)
        stored = {o.objective_id: o for o in self.store.list_objectives(*self.ids)}
        return [stored[r["objective_id"]] for r in rows if _is_active(r)]


class _LockedCompany(NamedTuple):
    """A registry company inside the lock of its engagement record."""

    session: Session
    company_uuid: str
    company_id: str
    name: str
    sector: str | None


class Desk:
    """The engagements a user changes."""

    def __init__(self, store: PostgresEngagementStore, by: str) -> None:
        self.store, self.by = store, by

    @contextmanager
    def editing(self, engagement_id: str, closed: bool = False) -> Iterator[Editing]:
        """The engagement, which must be open (`closed`: must be closed), until the end of the block; an error stores nothing."""
        with transaction(self.store.dsn) as session:
            found = session.get(StwEngagementModel, engagement_id)
            if found is None:
                raise DeskError(404, "Engagement not found")
            company_id = found.company_id
        with self.store.lock(company_id) as session:
            engagement = Editing(self.store, session, engagement_id, self.by)
            if (engagement.row.status in OPEN_ENGAGEMENT) == closed:
                raise DeskError(409, "This engagement is open." if closed else "This engagement is closed.")
            yield engagement

    def start(self, body: StartIn) -> str:
        with self._company(str(body.company_uuid)) as company:
            if found := open_on_theme(company.session, company.company_uuid, body.theme_id):
                raise AlreadyOpen(current_names(company.session)[body.theme_id], found)
            engagement = self._opened(company, body.theme_id, body.lead, purpose=body.purpose,
                                      question=body.question if body.purpose == "information" else None)
            if body.purpose == "information":
                engagement.log("started", "Information talk started", body.question)
            else:
                _add_goal(engagement, body.goal, body.until, body.measured_by)
                engagement.log("started", "Goal set", body.goal, f"Until {body.until}")
        return engagement.ids[1]

    def open_or_start(self, company_uuid: str, theme_id: ThemeId, lead: str, why: str) -> tuple[str, str]:
        """(company id, engagement id) of the open engagement on the theme. Without one it is started, with no goal yet."""
        with self._company(company_uuid) as company:
            found = open_on_theme(company.session, company_uuid, theme_id)
            if found is None:
                engagement = self._opened(company, theme_id, lead, purpose="change")
                engagement.log("started", "Engagement started", why)
                return engagement.ids
            row = company.session.get(StwEngagementModel, found)
            return row.company_id, row.engagement_id

    @contextmanager
    def _company(self, company_uuid: str) -> Iterator[_LockedCompany]:
        with transaction(self.store.dsn) as session:
            known = _rows(session, "SELECT name, sector FROM companies WHERE id = :c", c=company_uuid)
            if not known:
                raise DeskError(404, f"Unknown company {company_uuid}")
            company_id = stewardship_company_id(session, uuid.UUID(company_uuid))
        with self.store.lock(company_id) as session:
            yield _LockedCompany(session, company_uuid, company_id, **known[0])

    def _opened(self, company: _LockedCompany, theme_id: ThemeId, lead: str, **details: str | None) -> Editing:
        _, issue = self.store.open_issue(
            company.company_id, company.name, theme=THEMES[theme_id].name, source=TriggerSource.ANALYST_RAISED,
            sector=company.sector, company_uuid=uuid.UUID(company.company_uuid))
        engagement = Editing(self.store, company.session, issue.issue_id, self.by)
        engagement.row.lead_engager = lead
        engagement.set_details(theme_id=theme_id, **details)
        return engagement

    def set_goal(self, engagement_id: str, body: GoalIn) -> None:
        with self.editing(engagement_id) as e:
            goal = next(iter(e.active_objectives()), None)
            if goal is None:
                _add_goal(e, body.goal, body.until, body.measured_by)
                e.log("goal", "Goal set", body.goal, f"Until {body.until}", body.reason)
                e.set_details(purpose="change")
            else:
                _change_goal(e, goal, body)
            if body.lead:
                _set_lead(e, body.lead)

    def wait(self, engagement_id: str, body: WaitIn) -> None:
        with self.editing(engagement_id) as e:
            until = today() + timedelta(days=body.days)
            self.store.set_next_step(*e.ids, "Check for a reply", until)
            e.set_details(wait_until=until.isoformat())
            e.log("wait", f"Wait {body.days} days for a reply", f"Until {until}")

    def escalate(self, engagement_id: str, body: EscalateIn) -> None:
        with self.editing(engagement_id) as e:
            taken = e.details.get("escalation") or []
            if taken and _LADDER.index(body.step) <= _LADDER.index(taken[-1]["step"]):
                raise DeskError(409, "This step is not above the current one.")
            entry = {"step": body.step, "reason": body.reason, "agreed_with": body.agreed_with, "at": now_iso(), "by": self.by}
            e.set_details(escalation=[*taken, entry])
            stage = _STAGE_OF_STEP.get(body.step)
            if stage and ESCALATION_ORDER.index(stage) > ESCALATION_ORDER.index(_escalation_stage(e)):
                self.store.set_escalation_stage(*e.ids, stage, self.by, body.reason)
            if body.next_step:
                self.store.set_next_step(*e.ids, body.next_step, body.next_step_due)
            e.log("escalation", ESCALATION_STEPS[body.step], body.reason, body.agreed_with and f"Agreed with {body.agreed_with}")

    def set_joint(self, engagement_id: str, body: JointIn) -> None:
        """Any change of who takes part needs a new check; until then nothing counts as joint. Joining others is also a
        step of the escalation, unless a stronger one is taken already."""
        names = ", ".join(i.name for i in body.investors)
        with self.editing(engagement_id) as e:
            taken = e.details.get("escalation") or []
            if not taken or _LADDER.index("join_investors") > _LADDER.index(taken[-1]["step"]):
                entry = {"step": "join_investors", "reason": f"With {names}", "agreed_with": None, "at": now_iso(), "by": self.by}
                e.set_details(escalation=[*taken, entry])
            e.set_details(joint={**body.model_dump(), "state": "waiting", "check": None})
            _set_columns(e, _ALONE)
            e.log("joint", "Joint engagement, waiting for compliance", f"With {names}", body.our_part)

    def record_check(self, engagement_id: str, body: JointCheckIn) -> None:
        with self.editing(engagement_id) as e:
            joint = e.details.get("joint")
            if not joint:
                raise DeskError(409, "There is no joint engagement to check.")
            check = LegalCheck(checked_by=body.checked_by, checked_on=body.checked_on.isoformat(), note=body.note)
            e.set_details(joint={**joint, "state": "active", "check": check.model_dump()})
            _set_columns(e, {
                "collaboration_mode": "Collaborative", "coalition_name": ", ".join(i["name"] for i in joint["investors"]),
                "coalition_role": "Lead Engager" if joint["our_role"] == "lead" else "Active Participant"})
            e.log("joint", f"Joint engagement checked by {body.checked_by}", body.note, f"Checked on {body.checked_on}")

    def ask_view(self, engagement_id: str, body: AskViewIn) -> None:
        with self.editing(engagement_id) as e:
            e.set_details(investment_view={**body.model_dump(), "asked_at": now_iso(), "asked_by": self.by, "answer": None})
            e.log("view", f"Asked {body.to} for their view", body.question)

    def answer_view(self, engagement_id: str, body: AnswerViewIn) -> None:
        with self.editing(engagement_id) as e:
            asked = e.details.get("investment_view")
            if not asked:
                raise DeskError(409, "Nobody was asked yet.")
            e.set_details(investment_view={**asked, **body.model_dump(), "answered_at": now_iso(), "answered_by": self.by})
            e.log("view", f"View of {asked['to']}: {VIEW_ANSWERS[body.answer]}", body.text)

    def hand_over(self, engagement_id: str, body: HandOverIn) -> None:
        with self.editing(engagement_id) as e:
            _set_lead(e, body.lead, body.note)


def _escalation_stage(e: Editing) -> EscalationStage:
    stored = e.row.escalation_stage or EscalationStage.PRIVATE_ENGAGEMENT
    return EscalationStage(OLD_STAGES.get(stored, stored))


def _add_goal(e: Editing, goal: str, until: date, measured_by: str | None) -> None:
    e.store.add_objective(*e.ids, Objective(
        description=goal, objective_type=ObjectiveType.STRATEGIC, started_at=now_iso(), target_date=until.isoformat(),
        proof_statement=measured_by))


def _change_goal(e: Editing, goal: Objective, body: GoalIn) -> None:
    before = _day(goal.target_date)
    new_text, new_date = body.goal != goal.description, body.until.isoformat() != before
    if (new_text or new_date) and not body.reason:
        raise DeskError(422, "Changing the goal or its date needs a reason.")
    values = {"description": body.goal, "target_date": body.until.isoformat()}
    if "measured_by" in body.model_fields_set:
        values["proof_statement"] = body.measured_by
    e.store.update_objective(*e.ids, goal.objective_id, **values)
    if new_text or new_date:
        e.log("goal", "Goal changed", body.reason, new_text and f"Now: {body.goal} Before: {goal.description}",
              new_date and f"Until {body.until} instead of {before or 'no date'}")


def _set_lead(e: Editing, lead: str, note: str | None = None) -> None:
    """The company's entry on this year's list gets the new lead when it had the old one."""
    before = e.row.lead_engager
    if lead == before:
        return
    e.row.lead_engager = lead
    e.log("hand_over", f"Handed over to {lead}", before and f"Lead before: {before}", note)
    company = company_uuid_of(e.session, e.row.engagement_id)
    if before and company:
        lists.EngagementLists(e.store.dsn).hand_over(lists.this_year(), company, before, lead, e.by)


def _set_columns(e: Editing, values: dict[str, str | None]) -> None:
    for column, value in values.items():
        setattr(e.row, column, value)
