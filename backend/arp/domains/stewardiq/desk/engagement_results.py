"""How an engagement ends (spec `engagement-desk`, slice 2): checking a promise, which alone can take the step back,
closing and reopening."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, model_validator

from arp.domains.stewardiq.company_stewardship import OPEN_COMMITMENT, VERIFIED_COMMITMENT
from arp.domains.stewardiq.desk.engagement_actions import AlreadyOpen, Desk, Editing, OptionalText, Text
from arp.domains.stewardiq.desk.engagements import OurPart, Result, company_uuid_of, open_on_theme
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import INDIVIDUAL, theme_of
from arp.domains.stewardiq.war_room import _rows
from arp.schemas.common import now_iso
from arp.schemas.engagement import (
    MILESTONE_ORDER,
    Commitment,
    CommitmentStatus,
    InfluenceLevel,
    IssueStatus,
    MilestoneStage,
    ObjectiveResult,
    ObjectiveStatus,
)

RESULT_NAMES: dict[str, str] = {
    "reached": "Reached", "partly": "Partly reached", "not_reached": "Not reached", "finished": "Finished"}
OUR_PART_NAMES: dict[str, str] = {
    "company_confirms": "The company confirms our influence", "one_of_several": "We were one of several investors",
    "not_known": "Our part is not known"}
_OBJECTIVE_RESULT = {
    "reached": ObjectiveResult.ACHIEVED, "partly": ObjectiveResult.PARTIALLY_ACHIEVED, "not_reached": ObjectiveResult.NOT_ACHIEVED,
    "finished": None}
_INFLUENCE = {
    "company_confirms": InfluenceLevel.RECOGNISED, "one_of_several": InfluenceLevel.PROBABLE, "not_known": InfluenceLevel.NOT_DEMONSTRABLE}
_PROOF = {"evidence_url", "influence_evidence", "influence_level"}  # of an objective; the closing sets them, too
_KEPT = {"yes": "Promise kept", "partly": "Promise partly kept", "no": "Promise not kept"}


class CheckIn(BaseModel):
    kept: Literal["yes", "partly", "no"]
    evidence: Text
    rest: OptionalText = None
    rest_due: date | None = None

    @model_validator(mode="after")
    def _rest_when_partly(self) -> CheckIn:
        if self.kept == "partly" and not (self.rest and self.rest_due):
            raise ValueError("What is missing and its new date are needed.")
        return self


class CloseIn(BaseModel):
    result: Result
    what_changed: Text
    evidence: OptionalText = None
    our_part: OurPart
    note: OptionalText = None

    @model_validator(mode="after")
    def _with_evidence(self) -> CloseIn:
        if self.result in ("reached", "partly") and not self.evidence:
            raise ValueError("This result needs evidence.")
        return self


class OpenAgainIn(BaseModel):
    reason: Text


def check_promise(desk: Desk, engagement_id: str, commitment_id: str, body: CheckIn) -> None:
    with desk.editing(engagement_id) as e:
        promise = next((p for p in _promises(e) if p["commitment_id"] == commitment_id), None)
        if promise is None:
            raise DeskError(404, "Promise not found")
        if promise["status"] not in OPEN_COMMITMENT:
            raise DeskError(409, "This promise is already checked.")
        status = CommitmentStatus.MISSED if body.kept == "no" else CommitmentStatus.VERIFIED
        desk.store.update_commitment_status(*e.ids, commitment_id, status, desk.by, body.evidence)
        if body.kept == "partly":
            rest = Commitment(text=body.rest, target_date=body.rest_due.isoformat(), recorded_by=desk.by)
            desk.store.add_commitment(*e.ids, rest, source_activity_id=promise["source_activity_id"])
            e.set_details(partly_kept=[*(e.details.get("partly_kept") or []), commitment_id])
        title = _KEPT[body.kept]
        _move_step(e, title, back=body.kept == "no")
        e.log("promise", title, promise["text"], body.evidence,
              body.kept == "partly" and f"Still open: {body.rest}, until {body.rest_due}")


def _promises(e: Editing) -> list[dict]:
    return _rows(e.session, """
        SELECT commitment_id, text, status, source_activity_id FROM stw_commitments WHERE engagement_id = :e""", e=e.row.engagement_id)


def _move_step(e: Editing, reason: str, back: bool) -> None:
    """`Promised` while a promise is open, `Delivered` once one was kept in full, else back to how far the dialogue had
    come. Only a promise that was not kept moves the step `back`."""
    reached_on = None
    promises, partly = _promises(e), e.details.get("partly_kept") or []
    if any(p["status"] in OPEN_COMMITMENT for p in promises):
        stage = MilestoneStage.COMMITMENT_MADE
    elif any(p["status"] in VERIFIED_COMMITMENT and p["commitment_id"] not in partly for p in promises):
        stage = MilestoneStage.COMMITMENT_VERIFIED
    else:
        stage, reached_on = _before_promise(e)
    if not back and e.row.milestone_stage in MILESTONE_ORDER:
        stage = max(stage, MilestoneStage(e.row.milestone_stage), key=MILESTONE_ORDER.index)
    if e.row.milestone_stage != stage:
        e.store.set_milestone_stage(*e.ids, stage, reason=reason, changed_at=reached_on)


def _before_promise(e: Editing) -> tuple[MilestoneStage, str | None]:
    """How far the dialogue had come without the promise, and since when: a contact that brought the promise at once had
    also opened the dialogue on its day."""
    before = MILESTONE_ORDER[: MILESTONE_ORDER.index(MilestoneStage.COMMITMENT_MADE)]
    moves = _rows(e.session, """
        SELECT stage, changed_at FROM stw_transitions WHERE kind = 'milestone' AND engagement_id = :e AND changed_at IS NOT NULL
        ORDER BY changed_at""", e=e.row.engagement_id)
    stage = max([s for s in before if s in {m["stage"] for m in moves}] + [MilestoneStage.DIALOGUE_OPENED], key=before.index)
    since = next((m["changed_at"] for m in moves if m["stage"] in MILESTONE_ORDER[MILESTONE_ORDER.index(stage):]), None)
    return stage, since


def close(desk: Desk, engagement_id: str, body: CloseIn) -> None:
    with desk.editing(engagement_id) as e:
        is_talk = e.details.get("purpose") == "information"
        if (body.result == "finished") != is_talk:
            raise DeskError(422, "This result does not fit the purpose of the engagement.")
        objectives, now = e.active_objectives(), now_iso()
        is_link = (body.evidence or "").startswith(("https://", "http://"))
        proof = {"evidence_url": body.evidence if is_link else None, "influence_evidence": None if is_link else body.evidence}
        before = {o.objective_id: o.model_dump(mode="json", include=_PROOF) for o in objectives}
        for objective in objectives:
            desk.store.update_objective(
                *e.ids, objective.objective_id, status=ObjectiveStatus.CLOSED, result=_OBJECTIVE_RESULT[body.result],
                outcome=body.what_changed, influence_level=_INFLUENCE[body.our_part], closed_at=now,
                **(proof if body.evidence else {}))
        desk.store.set_issue_status(*e.ids, IssueStatus.RESOLVED if body.result == "reached" else IssueStatus.CLOSED)
        e.set_details(result={**body.model_dump(), "at": now, "by": desk.by, "objective_ids": list(before), "before": before})
        e.log("closed", f"Closed: {RESULT_NAMES[body.result]}", body.what_changed, body.evidence and f"Evidence: {body.evidence}",
              OUR_PART_NAMES[body.our_part], body.note and f"Note to the investment team: {body.note}")


def reopen(desk: Desk, engagement_id: str, body: OpenAgainIn) -> None:
    """Takes back what the closing set; the closing itself stays under `What happened`."""
    with desk.editing(engagement_id, closed=True) as e:
        _refuse_second_on_theme(e)
        for objective_id, proof in (e.details.get("result") or {}).get("before", {}).items():
            desk.store.update_objective(
                *e.ids, objective_id, status=ObjectiveStatus.IN_PROGRESS, result=None, outcome=None, closed_at=None, **proof)
        desk.store.set_issue_status(*e.ids, IssueStatus.OPEN)
        e.set_details(result=None)
        e.log("reopened", "Opened again", body.reason)


def _refuse_second_on_theme(e: Editing) -> None:
    """Another engagement on the theme may have been started since the closing."""
    company, stored = company_uuid_of(e.session, e.row.engagement_id), e.details.get("theme_id")
    names = current_names(e.session)
    theme_id = theme_of(stored, e.row.theme, e.row.fir_theme, names)
    if company and (stored or theme_id != INDIVIDUAL) and (found := open_on_theme(e.session, company, theme_id)):
        raise AlreadyOpen(names[theme_id], found)
