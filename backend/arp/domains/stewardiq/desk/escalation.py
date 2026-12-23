"""The ladder of six escalation stages and the log of an engagement (spec `company-360`, decisions 1 to 3). Everything here
reads; what a person does is `engagement_actions.escalate`. Old entries are mapped on read and never rewritten."""

from __future__ import annotations

from typing import Literal

from sqlalchemy.orm import Session

from arp.domains.stewardiq.company_stewardship import _day
from arp.domains.stewardiq.war_room import _rows
from arp.schemas.engagement import ESCALATION_ORDER, OLD_STAGES, EscalationStage

EscalationStep = Literal[
    "private_engagement", "written_escalation_to_board", "escalation_to_chair", "vote_against_management",
    "file_or_cofile_resolution", "public_statement"]

STAGE_LABELS: dict[str, str] = {
    "private_engagement": "Private Engagement",
    "written_escalation_to_board": "Written Escalation to Board",
    "escalation_to_chair": "Escalation to Chair",
    "vote_against_management": "Vote Against Management",
    "file_or_cofile_resolution": "File / Co-file Resolution",
    "public_statement": "Public Statement",
}
STAGES: list[str] = [stage.value for stage in ESCALATION_ORDER]
# The two old desk steps that were stages. `call_with_pm`, `join_investors` and `propose_reduce` are none.
OLD_STEPS = {"letter_to_chair": "escalation_to_chair", "recommend_vote_against": "vote_against_management"}

TRANSITIONS = """
    SELECT engagement_id, stage, decided_by, reason, changed_at FROM stw_transitions
    WHERE kind = 'escalation' AND engagement_id IN :ids ORDER BY changed_at NULLS FIRST, transition_id"""
MEETINGS = "SELECT meeting_id, meeting_date, meeting_type FROM vote_meetings WHERE meeting_id IN :ids"


def stage_of(stored: str | None) -> str:
    """The stage of a stored `escalation_stage`, old values mapped; an engagement without one is at stage 1."""
    return OLD_STAGES.get(stored, stored) if stored else EscalationStage.PRIVATE_ENGAGEMENT.value


def top_stage(*stages: str | None) -> str:
    """The highest of these; what is none counts for nothing."""
    return max((stage_of(s) for s in stages if s), key=STAGES.index, default=STAGES[0])


def logs_of(session: Session, engagements: list[dict]) -> dict[str, list[dict]]:
    """Per engagement id its log, oldest first (decision 2); two queries however many engagements. `engagements` are the rows of
    `engagements.ENGAGEMENTS`."""
    ids = [e["engagement_id"] for e in engagements]
    transitions = _rows(session, TRANSITIONS, ids=ids) if ids else []
    entries = {e["engagement_id"]: (e["more"] or {}).get("escalation") or [] for e in engagements}
    wanted = sorted({x["meeting_id"] for taken in entries.values() for x in taken if x.get("meeting_id")})
    meetings = {m["meeting_id"]: m for m in _rows(session, MEETINGS, ids=wanted)} if wanted else {}
    changes: dict[str, list[dict]] = {i: [] for i in ids}
    for t in transitions:
        changes[t["engagement_id"]].append(t)
    return {i: _log(entries[i], changes[i], meetings) for i in ids}


def _log(entries: list[dict], transitions: list[dict], meetings: dict[str, dict]) -> list[dict]:
    """Every stage once: from its oldest entry, else from its oldest transition. Stage 1 is no escalation."""
    out: dict[str, dict] = {}
    for x in entries:
        step = OLD_STEPS.get(x.get("step"), x.get("step"))
        if step in STAGES[1:] and step not in out:
            meeting = meetings.get(x.get("meeting_id"))
            out[step] = {
                "step": step, "reason": x.get("reason"), "agreed_with": x.get("agreed_with"), "owner": x.get("owner"),
                "meeting": meeting and {"meeting_id": meeting["meeting_id"], "date": _day(meeting["meeting_date"]),
                                        "meeting_type": meeting["meeting_type"]},
                "at": x.get("at"), "by": x.get("by")}
    for t in transitions:
        step = stage_of(t["stage"])
        if step in STAGES[1:] and step not in out:
            out[step] = {"step": step, "reason": t["reason"], "agreed_with": None, "owner": None, "meeting": None,
                         "at": t["changed_at"], "by": t["decided_by"]}
    return sorted(out.values(), key=lambda x: (x["at"] is not None, _day(x["at"]) or "", STAGES.index(x["step"])))
