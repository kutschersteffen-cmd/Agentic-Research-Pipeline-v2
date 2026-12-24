"""The stored record of the engagement goals as the VOICE rule reads it (spec `voice-influence`, decisions 1, 3 to 6 and 9):
which contacts, promises and escalation stages belong to a goal, which of them count, and our role. Read-only."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import AppDocument
from arp.domains.stewardiq.company_stewardship import VERIFIED_COMMITMENT, _day, _is_active, _kind
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS
from arp.domains.stewardiq.desk.escalation import STAGE_LABELS, logs_of
from arp.domains.stewardiq.voice import rule
from arp.domains.stewardiq.voice.facts import NAMESPACE, ContactDetails, Excluded, Facts
from arp.domains.stewardiq.voice.words import CONTACT_CHANNELS, REQUESTS, TYPE_OF_KIND, WRITTEN_TYPES, Role
from arp.domains.stewardiq.war_room import _rows

NEVER_COUNTED = {"PM Voice Capture": "An internal note is not a contact.", "Other": "This channel is not a contact with the company."}
NOT_SENT = "A draft that was not sent is not a contact."

_OBJECTIVES = """
    SELECT objective_id, engagement_id, description, status, objective_status, result, started_at, closed_at
    FROM stw_objectives {where} ORDER BY started_at NULLS LAST, objective_id"""
_CONTACTS = """
    SELECT activity_id, engagement_id, objective_id, occurred_at, type, activity_type, channel, summary, workflow_status,
           company_counterparty_level, extension_metadata -> 'contact' AS contact
    FROM stw_activities WHERE engagement_id IN :ids ORDER BY occurred_at NULLS LAST, activity_id"""
_PROMISES = """
    SELECT commitment_id, engagement_id, objective_id, text, made_at, status
    FROM stw_commitments WHERE engagement_id IN :ids ORDER BY made_at NULLS LAST, commitment_id"""


class LinkRow(ContactDetails):
    """A contact, a promise or an escalation stage of the engagement, seen from one goal."""

    id: str  # `contact:<activity_id>`, `promise:<commitment_id>` or `escalation:<stage>`
    kind: Literal["contact", "promise", "escalation"]
    day: str | None
    title: str
    type: str | None = None  # of a contact; without one it does not count
    by_itself: bool  # linked without a person linking it
    why_not: str | None = None  # it can never count
    excluded: Excluded | None = None


class LinkRows(BaseModel):
    linked: list[LinkRow] = []
    not_linked: list[LinkRow] = []

    def in_use(self, kind: str) -> list[LinkRow]:
        return [r for r in self.linked if r.kind == kind and not r.excluded]


@dataclass(frozen=True)
class StoredRow:
    """A row of the engagement before a goal is asked: what `LinkRow` shows of it, and the goal it names."""

    shown: LinkRow
    objective_id: str | None
    type_is_stored: bool = False
    kept: bool = False  # a promise that was kept


@dataclass(frozen=True)
class Goal:
    row: dict  # of `_OBJECTIVES`
    engagement: dict  # of `ENGAGEMENTS`
    facts: Facts
    stored: list[StoredRow]
    rows: LinkRows
    role: Role
    active: bool
    assessment: rule.Assessment

    def find(self, link_id: str) -> StoredRow | None:
        return next((r for r in self.stored if r.shown.id == link_id), None)


def read_goals(session: Session, objective_id: str | None = None) -> list[Goal]:
    """Every goal, or the one asked for (an empty list when it is unknown); the same few queries however many goals."""
    where = "WHERE engagement_id = (SELECT engagement_id FROM stw_objectives WHERE objective_id = :o)" if objective_id else ""
    objectives = _rows(session, _OBJECTIVES.format(where=where), **({"o": objective_id} if objective_id else {}))
    if not objectives:
        return []
    ids = sorted({o["engagement_id"] for o in objectives})
    engagements = {e["engagement_id"]: e for e in _rows(session, f"{ENGAGEMENTS} WHERE e.engagement_id IN :ids", ids=ids)}
    stored, facts = _stored_rows(session, list(engagements.values())), _facts(session, objective_id)
    our_names = desk_settings(session).our_names
    goals_of: dict[str, int] = defaultdict(int)
    for o in objectives:
        goals_of[o["engagement_id"]] += 1
    return [
        _goal(o, engagements[o["engagement_id"]], facts.get(o["objective_id"], Facts()), stored[o["engagement_id"]],
              only_goal=goals_of[o["engagement_id"]] == 1, our_names=our_names)
        for o in objectives if objective_id in (None, o["objective_id"])]


def _facts(session: Session, objective_id: str | None) -> dict[str, Facts]:
    wanted = select(AppDocument.doc_key, AppDocument.payload).where(AppDocument.namespace == NAMESPACE)
    if objective_id:
        wanted = wanted.where(AppDocument.doc_key == objective_id)
    return {key: Facts.model_validate(payload) for key, payload in session.execute(wanted)}


def _stored_rows(session: Session, engagements: list[dict]) -> dict[str, list[StoredRow]]:
    """Per engagement its contacts, promises and escalation stages, each kind oldest first."""
    ids, out = [e["engagement_id"] for e in engagements], defaultdict(list)
    for c in _rows(session, _CONTACTS, ids=ids):
        out[c["engagement_id"]].append(_stored_contact(c))
    for p in _rows(session, _PROMISES, ids=ids):
        shown = LinkRow(id=f"promise:{p['commitment_id']}", kind="promise", day=_day(p["made_at"]), title=p["text"], by_itself=False)
        out[p["engagement_id"]].append(StoredRow(shown, p["objective_id"], kept=p["status"] in VERIFIED_COMMITMENT))
    for engagement_id, log in logs_of(session, engagements).items():
        for x in log:
            shown = LinkRow(
                id=f"escalation:{x['step']}", kind="escalation", day=_day(x["at"]), title=STAGE_LABELS[x["step"]], by_itself=False)
            out[engagement_id].append(StoredRow(shown, None))
    return out


def _stored_contact(c: dict) -> StoredRow:
    details, kind = c["contact"] or {}, _kind(c["activity_type"], c["type"])
    type_ = c["channel"] if c["channel"] in CONTACT_CHANNELS else TYPE_OF_KIND.get(kind)
    why_not = NEVER_COUNTED.get(c["channel"])
    if kind == "other" and type_ in WRITTEN_TYPES and c["workflow_status"] == "draft":
        why_not = NOT_SENT
    shown = LinkRow(
        id=f"contact:{c['activity_id']}", kind="contact", day=_day(c["occurred_at"]), title=details.get("title") or c["summary"] or "Contact",
        type=type_, level=details.get("level") or c["company_counterparty_level"], answer_requested=details.get("answer_requested"),
        started_by=details.get("started_by"), our_side=(details.get("our_side") or "").strip()[:200] or None, by_itself=False, why_not=why_not)
    return StoredRow(shown, c["objective_id"], type_is_stored=type_ is not None)


def _goal(row: dict, engagement: dict, facts: Facts, stored: list[StoredRow], only_goal: bool, our_names: list[str]) -> Goal:
    rows = _link_rows(row["objective_id"], facts, stored, only_goal)
    role, active = _role(engagement, facts, rows), _is_active(row)
    kept = {r.shown.id for r in stored if r.kept}
    record = rule.GoalRecord(
        role=role, is_dialogue=engagement["interaction_class"] == "Dialogue",
        has_goal=bool((row["description"] or "").strip()),
        has_reason=bool((engagement["rationale"] or "").strip() or facts.in_use("reason")),
        active=active, not_achieved=row["result"] == "not_achieved",
        contacts=_counted(rows, role), kept_promise=any(p.id in kept for p in rows.in_use("promise")),
        promise_days=_days(rows, "promise"), escalation_days=_days(rows, "escalation"),
        names=tuple(filter(None, [*our_names, (engagement["coalition_name"] or "").strip()])), **_from_records(facts))
    return Goal(row, engagement, facts, stored, rows, role, active, rule.assess(record))


def _link_rows(objective_id: str, facts: Facts, stored: list[StoredRow], only_goal: bool) -> LinkRows:
    rows = LinkRows()
    for r in stored:
        if r.objective_id not in (None, objective_id):
            continue  # it belongs to another goal
        link = facts.links.get(r.shown.id)
        by_itself = r.objective_id == objective_id or only_goal
        shown = r.shown.model_copy(update={"by_itself": by_itself, "excluded": link and link.excluded})
        if added := facts.contacts.get(r.shown.id.partition(":")[2]) if r.shown.kind == "contact" else None:
            shown = shown.model_copy(update=added.model_dump(exclude={"by", "at"}, exclude_none=True))
        is_linked = not shown.why_not and (by_itself or (link is not None and link.linked))
        (rows.linked if is_linked else rows.not_linked).append(shown)
    return rows


def _role(engagement: dict, facts: Facts, rows: LinkRows) -> Role:
    if engagement["collaboration_mode"] == "Individual":
        return "bilateral"
    if engagement["coalition_role"] in ("Lead Engager", "Co-Lead") and facts.in_use("role"):
        return "lead"
    return "active" if any(c.our_side and c.day and c.type for c in rows.in_use("contact")) else "passive"


def _counted(rows: LinkRows, role: Role) -> tuple[rule.CountedContact, ...]:
    """For the roles lead and active support only contacts with our people count."""
    ours_only = role in ("lead", "active")
    return tuple(
        rule.CountedContact(date.fromisoformat(c.day), c.type, c.level, c.answer_requested, c.started_by, c.about_obstacle)
        for c in rows.in_use("contact") if c.day and c.type and (c.our_side or not ours_only))


def _days(rows: LinkRows, kind: str) -> tuple[date, ...]:
    return tuple(date.fromisoformat(r.day) for r in rows.in_use(kind) if r.day)


def _from_records(facts: Facts) -> dict:
    """The parts of a `GoalRecord` that only people add."""
    out: dict = {}
    if request := facts.in_use("request"):
        out |= {"goal_type": REQUESTS[request["request"]].goal_type, "terms": tuple(request["terms"])}
    if change := facts.in_use("change"):
        out["change"] = rule.Change(change["document"], date.fromisoformat(change["date"]), change["proven"], change["total"])
    if value := facts.in_use("added_value"):
        out["added_value"] = value["value"]
    for kind in ("obstacle", "obstacle_removed"):
        if found := facts.in_use(kind):
            out[kind] = rule.Dated(found["document"], date.fromisoformat(found["date"]))
    if found := facts.in_use("recognition"):
        out["recognition"] = rule.Recognition(found["document"], date.fromisoformat(found["date"]), found["quote"])
    return out
