"""What a person does to an open engagement on the desk (spec `engagement-desk`, slice 2): start it, change its goal, wait,
escalate, act jointly, ask the investment team, hand it over. Checking a promise, closing and reopening are
`engagement_results.py`. Every action runs under the store's lock of the company and is kept under `What happened`."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, NamedTuple

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy.orm import Session

from arp.db.postgres_models import StwEngagementModel, StwObjectiveVoteLinkModel
from arp.db.session import transaction
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.company_stewardship import OPEN_ENGAGEMENT, _day, _is_active
from arp.domains.stewardiq.desk import lists
from arp.domains.stewardiq.desk.engagements import (
    Investor,
    LegalCheck,
    Purpose,
    ViewAnswer,
    company_uuid_of,
    open_on_theme,
    today,
)
from arp.domains.stewardiq.desk.escalation import STAGE_LABELS, STAGES, EscalationStep, logs_of, top_stage
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import THEMES, ThemeId
from arp.domains.stewardiq.vote_store import CONTESTING
from arp.domains.stewardiq.war_room import _rows, stewardship_company_id
from arp.schemas.common import now_iso
from arp.schemas.engagement import EscalationStage, Objective, ObjectiveType, TriggerSource
from arp.storage.postgres_engagement_store import PostgresEngagementStore

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
OptionalText = Annotated[str | None, AfterValidator(lambda text: (text or "").strip() or None)]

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
    owner: OptionalText = None
    meeting_id: OptionalText = None
    against_item_ids: list[Text] = Field(default_factory=list)

    @model_validator(mode="after")
    def _items_need_a_vote_stage_and_a_meeting(self) -> EscalateIn:
        if self.against_item_ids and STAGES.index(self.step) < STAGES.index("vote_against_management"):
            raise ValueError("Items can be named from stage 4 on.")
        if self.against_item_ids and not self.meeting_id:
            raise ValueError("Items need a meeting.")
        return self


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
        self.last_title: str | None = None  # of what was logged last

    @property
    def details(self) -> dict:
        return self.row.extension_metadata or {}

    def set_details(self, **values) -> None:
        """Values without a column of their own; None takes one away."""
        merged = {**self.details, **values}
        self.row.extension_metadata = {k: v for k, v in merged.items() if v is not None}

    def log(self, kind: str, title: str, *texts: str | None) -> None:
        self.last_title = title
        text = " ".join(t if t.endswith((".", "!", "?")) else f"{t}." for t in texts if t)
        self.store.log_desk_event(*self.ids, kind=kind, title=title, text=text or None, by=self.by)

    def active_objectives(self) -> list[Objective]:
        """Oldest first; the first one is the goal."""
        rows = _rows(self.session, """
            SELECT objective_id, status, objective_status, result, closed_at FROM stw_objectives
            WHERE engagement_id = :e ORDER BY started_at NULLS LAST, objective_id""", e=self.row.engagement_id)
        stored = {o.objective_id: o for o in self.store.list_objectives(*self.ids)}
        return [stored[r["objective_id"]] for r in rows if _is_active(r)]


class LockedCompany(NamedTuple):
    """A registry company and the open session that holds its lock."""

    company_uuid: uuid.UUID
    company_id: str  # of the engagement store
    name: str
    sector: str | None
    session: Session


class Desk:
    """The engagements a user changes."""

    def __init__(self, store: PostgresEngagementStore, by: str) -> None:
        self.store, self.by = store, by

    @contextmanager
    def editing(self, engagement_id: str, closed: bool = False) -> Iterator[Editing]:
        """The engagement, which must be open (`closed`: must be closed), until the end of the block; an error stores nothing.
        What changed the case study gets its version afterwards."""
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
        CaseStudies(self.store.dsn, self.store).after_change(engagement_id, engagement.last_title)

    @contextmanager
    def company(self, company_uuid: uuid.UUID) -> Iterator[LockedCompany]:
        """A registry company under its lock until the end of the block; an error stores nothing."""
        with transaction(self.store.dsn) as session:
            known = _rows(session, "SELECT name, sector FROM companies WHERE id = :c", c=str(company_uuid))
            if not known:
                raise DeskError(404, f"Unknown company {company_uuid}")
            company_id = stewardship_company_id(session, company_uuid)
        with self.store.lock(company_id) as session:
            yield LockedCompany(company_uuid, company_id, known[0]["name"], known[0]["sector"], session)

    def start_on(self, company: LockedCompany, theme_id: str, lead: str, purpose: str = "change") -> Editing:
        """A new engagement on a theme, without a goal yet. The caller has asked `open_on_theme` first."""
        _, issue = self.store.open_issue(
            company.company_id, company.name, theme=THEMES[theme_id].name, source=TriggerSource.ANALYST_RAISED,
            sector=company.sector, company_uuid=company.company_uuid)
        engagement = Editing(self.store, company.session, issue.issue_id, self.by)
        engagement.row.lead_engager = lead
        engagement.set_details(theme_id=theme_id, purpose=purpose)
        return engagement

    def start(self, body: StartIn) -> str:
        with self.company(body.company_uuid) as company:
            if found := open_on_theme(company.session, str(body.company_uuid), body.theme_id):
                raise AlreadyOpen(current_names(company.session)[body.theme_id], found)
            engagement = self.start_on(company, body.theme_id, body.lead, body.purpose)
            if body.purpose == "information":
                engagement.set_details(question=body.question)
                engagement.log("started", "Information talk started", body.question)
            else:
                _add_goal(engagement, body.goal, body.until, body.measured_by)
                engagement.log("started", "Goal set", body.goal, f"Until {body.until}")
            engagement_id = engagement.row.engagement_id
        CaseStudies(self.store.dsn, self.store).after_change(engagement_id, engagement.last_title)
        return engagement_id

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
        """One more stage of the ladder (spec `company-360`, decisions 1, 2 and 9). The entry, the stage and the links of the named
        items are stored together or not at all."""
        with self.editing(engagement_id) as e:
            items = list(dict.fromkeys(body.against_item_ids))
            _check_meeting(e, body.meeting_id, items)
            log = logs_of(e.session, [{"engagement_id": engagement_id, "more": e.details}])[engagement_id]
            if STAGES.index(body.step) <= STAGES.index(top_stage(e.row.escalation_stage, *(x["step"] for x in log))):
                raise DeskError(409, "This step is not above the current one.")
            if items:
                _link_items(e, body.reason, items)
            entry = {
                "step": body.step, "reason": body.reason, "agreed_with": body.agreed_with, "owner": body.owner or e.row.lead_engager,
                "meeting_id": body.meeting_id, "against_item_ids": items, "at": now_iso(), "by": self.by}
            e.set_details(escalation=[*(e.details.get("escalation") or []), entry])
            self.store.set_escalation_stage(*e.ids, EscalationStage(body.step), self.by, body.reason)
            if body.next_step:
                self.store.set_next_step(*e.ids, body.next_step, body.next_step_due)
            e.log("escalation", STAGE_LABELS[body.step], body.reason, body.agreed_with and f"Agreed with {body.agreed_with}")

    def set_joint(self, engagement_id: str, body: JointIn) -> None:
        """Any change of who takes part needs a new check; until then nothing counts as joint. It is no step of the ladder."""
        names = ", ".join(i.name for i in body.investors)
        with self.editing(engagement_id) as e:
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


def _check_meeting(e: Editing, meeting_id: str | None, item_ids: list[str]) -> None:
    """The linked meeting is one of this company, not past, and the items are of it and put by the company (404, then 422)."""
    if not meeting_id:
        return
    company = company_uuid_of(e.session, e.row.engagement_id)
    found = _rows(e.session, "SELECT company_uuid, meeting_date FROM vote_meetings WHERE meeting_id = :m", m=meeting_id)
    if not found or not company or found[0]["company_uuid"] != company:
        raise DeskError(404, "Meeting not found.")
    if (_day(found[0]["meeting_date"]) or "9999") < today().isoformat():
        raise DeskError(422, "The meeting is in the past.")
    if item_ids:
        items = _rows(e.session, "SELECT item_id, proponent FROM vote_items WHERE meeting_id = :m AND item_id IN :ids", m=meeting_id, ids=item_ids)
        if len(items) != len(item_ids):
            raise DeskError(422, "An item is not of this meeting.")
        if any((i["proponent"] or "").strip().lower() in CONTESTING for i in items):
            raise DeskError(422, "Only items of the company can be voted against.")


def _link_items(e: Editing, reason: str, item_ids: list[str]) -> None:
    """A warning on each item beside the goal. A link that says the item was reviewed stays; an alignment check is replaced."""
    goal = next(iter(e.active_objectives()), None)
    if goal is None:
        raise DeskError(409, "Set an objective first.")
    for item_id in item_ids:
        link = e.session.get(StwObjectiveVoteLinkModel, (goal.objective_id, item_id))
        if link is None:
            e.session.add(StwObjectiveVoteLinkModel(
                objective_id=goal.objective_id, vote_item_id=item_id, link_type="conditional_warning", link_note=reason,
                created_at=datetime.now(UTC)))
        elif link.link_type != "historical_context":
            link.link_type, link.link_note, link.created_at = "conditional_warning", reason, datetime.now(UTC)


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
