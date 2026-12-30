"""The Stewardship page of one company (spec `company-stewardship-page`): programmes, engagements with their five steps
and every contact. Read-only; the shareholder meetings come from `war_room.meetings`."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from arp.domains.stewardiq.case_studies.content import SIMULATED_SOURCES
from arp.domains.stewardiq.desk.escalation import logs_of, top_stage
from arp.domains.stewardiq.desk.lists import Entry, entry_of, this_year
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import INDIVIDUAL, theme_of
from arp.domains.stewardiq.war_room import _by_engagement, _Issuer, _programmes, _rows, stewardship_company_id
from arp.schemas.engagement import FIR_THEME_LABELS

STEPS = ("Goal set", "Contacted", "Acknowledged", "Promised", "Delivered")
STEP_OF_STAGE = {
    "identified": "Goal set", "contacted": "Contacted", "dialogue_opened": "Acknowledged",
    "response_received": "Acknowledged", "commitment_made": "Promised", "commitment_verified": "Delivered",
}
EXAMPLE_SOURCES = SIMULATED_SOURCES | {"war_room_demo"}
OPEN_ENGAGEMENT = ("open", "stalled")
OPEN_COMMITMENT = ("open", "Monitoring")
VERIFIED_COMMITMENT = ("verified", "Fulfilled")
ANSWERED_KINDS = ("call", "meeting")  # the company took part, so it answered
_KINDS = ("call", "meeting", "letter", "email")
_ENDED = ("closed", "achieved", "unachieved", "abandoned")
_LABELS = {str(theme.value): label for theme, label in FIR_THEME_LABELS.items()}


def theme_name(theme: str | None, fir_theme: str | None) -> str:
    """The label of the reporting theme, else the stored theme in words: `board_pay` as `Board pay`."""
    if fir_theme in _LABELS:
        return _LABELS[fir_theme]
    words = (theme or "").replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else "No theme"


def desk_theme(e: dict, names: dict[str, str]) -> str:
    """The engagement theme of the desk; one that is none of the eight keeps its own name."""
    theme_id = theme_of(e["theme_id"], e["theme"], e["fir_theme"], names)
    return names[theme_id] if e["theme_id"] or theme_id != INDIVIDUAL else theme_name(e["theme"], e["fir_theme"])


def _day(iso: str | None) -> str | None:
    """The UTC day of a stored time stamp. Target dates are free text, so what is no date stays as it is."""
    if not iso:
        return None
    try:
        at = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return (at.astimezone(UTC) if at.tzinfo else at).date().isoformat()


def _kind(activity_type: str | None, type_: str) -> str:
    kind = activity_type or type_
    if kind == "agm_intervention":
        return "shareholder_meeting"
    return kind if kind in _KINDS else "other"


def is_answered(kind: str, contact: dict | None) -> bool:
    return kind in ANSWERED_KINDS or bool((contact or {}).get("answered"))


def _is_active(objective: dict) -> bool:
    states = [(objective[k] or "").lower() for k in ("status", "objective_status")]
    ended = any(s in _ENDED or s.startswith("closed -") for s in states)
    return not (ended or objective["closed_at"] or objective["result"])


def step_dates(step: str, transitions: list[dict], objectives: list[dict], commitments: list[dict]) -> list[dict]:
    """The five steps with the day each was reached first, none after the current `step`: a promise not kept takes it back.
    `transitions` come oldest first. A promise not kept no longer counts for `Promised`: the oldest other one does."""
    dates: dict[str, str | None] = {}
    for t in transitions:
        if t["stage"] in STEP_OF_STAGE:
            dates.setdefault(STEP_OF_STAGE[t["stage"]], _day(t["changed_at"]))
    if any(c["status"] == "missed" for c in commitments):
        dates["Promised"] = min((_day(c["made_at"]) for c in commitments if c["status"] != "missed" and c["made_at"]), default=None)
    dates["Goal set"] = min((_day(o["started_at"]) for o in objectives if o["started_at"]), default=None)
    reached = STEPS[: STEPS.index(step) + 1]
    return [{"name": s, "date": dates.get(s) if s in reached else None} for s in STEPS]


def _of(rows: list[dict], engagement_id: str) -> list[dict]:
    return [r for r in rows if r["engagement_id"] == engagement_id]


def commitment_status(status: str) -> str:
    return "open" if status in OPEN_COMMITMENT else "verified" if status in VERIFIED_COMMITMENT else "missed"


def _engagement(
    e: dict, names: dict[str, str], objectives: list[dict], commitments: list[dict], transitions: list[dict], log: list[dict],
) -> dict:
    is_open = e["status"] in OPEN_ENGAGEMENT
    next_step, step = e["next_step"], STEP_OF_STAGE.get(e["milestone_stage"], STEPS[0])
    return {
        "engagement_id": e["engagement_id"], "company_id": e["company_id"],
        "theme": theme_name(e["theme"], e["fir_theme"]), "desk_theme": desk_theme(e, names),
        "open": is_open, "simulated": e["source"] in EXAMPLE_SOURCES, "purpose": e["purpose"] or "change",
        "escalation_stage": top_stage(e["escalation_stage"], *(x["step"] for x in log)), "escalation": log,
        "lead": e["lead_engager"], "reason": e["source_detail"], "started_at": _day(e["started_at"]),
        "step": step,
        "steps": step_dates(step, transitions, objectives, commitments),
        "next_step": {"text": next_step["text"], "due": next_step.get("due")} if next_step else None,
        "objectives": [
            {"objective_id": o["objective_id"], "description": o["description"], "target_date": _day(o["target_date"]),
             "measured_by": o["proof_statement"]}
            for o in objectives if is_open and _is_active(o)],
        "promises": [
            {"commitment_id": c["commitment_id"], "text": c["text"], "made_at": _day(c["made_at"]),
             "due": _day(c["target_date"]), "contact_id": c["source_activity_id"]}
            for c in commitments if c["status"] in OPEN_COMMITMENT],
        "commitments": [
            {"commitment_id": c["commitment_id"], "text": c["text"], "made_at": _day(c["made_at"]), "due": _day(c["target_date"]),
             "status": commitment_status(c["status"]), "contact_id": c["source_activity_id"]}
            for c in commitments],
    }


def _contact(a: dict, theme: str) -> dict:
    more = a["contact"] or {}
    kind = _kind(a["activity_type"], a["type"])
    return {
        "contact_id": a["activity_id"], "engagement_id": a["engagement_id"], "objective_id": a["objective_id"], "theme": theme,
        "simulated": a["source"] in EXAMPLE_SOURCES, "date": _day(a["occurred_at"]), "kind": kind,
        "title": more.get("title"), "summary": a["summary"], "with_whom": a["participants"],
        "our_side": more.get("our_side"), "place": more.get("place"), "minutes": more.get("minutes"),
        "answered": is_answered(kind, more),
        "notes": more.get("notes"), "points": more.get("points") or [], "sent_text": more.get("sent_text"),
        "step_before": more.get("step_before"), "step_after": more.get("step_after"),
        "logged_by": a["logged_by"], "file": a["doc_ref"],
    }


def find_engagement(session: Session, cuuid: uuid.UUID, engagement_id: str) -> str | None:
    """The stewardship company that holds this engagement, when it is one of the registry company's."""
    return next((r["company_id"] for r in _by_engagement(
        session, "SELECT engagement_id, company_id FROM stw_engagements WHERE engagement_id IN :e", _Issuer(session, cuuid).eng_ids)
        if r["engagement_id"] == engagement_id), None)


def open_engagement_on(session: Session, cuuid: uuid.UUID, theme: str) -> tuple[str, str] | None:
    """(stewardship company, engagement) of the newest open engagement shown under this theme name."""
    rows = _by_engagement(session, """
        SELECT engagement_id, company_id, theme, fir_theme, status FROM stw_engagements
        WHERE engagement_id IN :e ORDER BY started_at DESC NULLS LAST, engagement_id""", _Issuer(session, cuuid).eng_ids)
    return next(((r["company_id"], r["engagement_id"]) for r in rows
                 if r["status"] in OPEN_ENGAGEMENT and theme_name(r["theme"], r["fir_theme"]).lower() == theme_name(theme, None).lower()), None)


def _selected_programmes(session: Session, cuuid: uuid.UUID, members: list[dict], engagements: list[dict]) -> list[dict]:
    """The programmes the company is enrolled in or confirmed for. `covered`: an open engagement works on it."""
    known = {p["programme_id"]: p for p in _rows(session, "SELECT programme_id, label, fir_theme FROM stw_programmes")}
    objectives = _by_engagement(session, "SELECT programme_id FROM stw_objectives WHERE engagement_id IN :e",
                                [e["engagement_id"] for e in engagements])
    names = {p["programme_id"]: p["label"] for p in _programmes(session, cuuid, objectives) if p["status"] == "enrolled"}
    for m in members:
        if m["status"] == "confirmed":
            names.setdefault(m["programme_id"], known.get(m["programme_id"], {}).get("label") or m["name"])
    ongoing = [e for e in engagements if e["status"] in OPEN_ENGAGEMENT]
    themes = {theme_name(e["theme"], e["fir_theme"]).lower() for e in ongoing}
    fir_themes = {e["fir_theme"] for e in ongoing if e["fir_theme"]}
    return [{"programme_id": pid, "label": label,
             "covered": label.lower() in themes or known.get(pid, {}).get("fir_theme") in fir_themes}
            for pid, label in names.items()]


def _listed_programmes(entry: Entry, engagements: list[dict], names: dict[str, str]) -> list[dict]:
    """The themes the company is on this year's engagement list for (spec `engagement-desk`, slice 1)."""
    ongoing = {theme_of(e["theme_id"], e["theme"], e["fir_theme"], names) for e in engagements
               if e["status"] in OPEN_ENGAGEMENT and (e["theme_id"] or theme_of(None, e["theme"], e["fir_theme"], names) != INDIVIDUAL)}
    return [{"programme_id": t, "label": names[t], "covered": t in ongoing} for t in entry.themes]


def company_stewardship(session: Session, cuuid: uuid.UUID, memberships: dict[str, list[dict]]) -> dict:
    """`memberships` is `ProgrammeLog.memberships()`: stewardship company id -> its programmes."""
    ids = _Issuer(session, cuuid).eng_ids
    engagements = _by_engagement(session, """
        SELECT engagement_id, company_id, source, theme, fir_theme, status, lead_engager, source_detail, started_at,
               milestone_stage, escalation_stage, extension_metadata -> 'next_step' AS next_step, extension_metadata ->> 'theme_id' AS theme_id,
               extension_metadata ->> 'purpose' AS purpose, extension_metadata AS more
        FROM stw_engagements WHERE engagement_id IN :e ORDER BY started_at DESC NULLS LAST, engagement_id""", ids)
    objectives = _by_engagement(session, """
        SELECT objective_id, engagement_id, description, target_date, proof_statement, status, objective_status, result,
               started_at, closed_at
        FROM stw_objectives WHERE engagement_id IN :e ORDER BY started_at NULLS LAST, objective_id""", ids)
    commitments = _by_engagement(session, """
        SELECT commitment_id, engagement_id, text, status, made_at, target_date, source_activity_id
        FROM stw_commitments WHERE engagement_id IN :e ORDER BY made_at NULLS LAST, commitment_id""", ids)
    transitions = _by_engagement(session, """
        SELECT engagement_id, stage, changed_at FROM stw_transitions
        WHERE kind = 'milestone' AND engagement_id IN :e ORDER BY changed_at NULLS LAST, transition_id""", ids)
    activities = _by_engagement(session, """
        SELECT activity_id, engagement_id, objective_id, source, occurred_at, type, activity_type, summary, participants,
               logged_by, doc_ref, extension_metadata -> 'contact' AS contact
        FROM stw_activities WHERE engagement_id IN :e ORDER BY occurred_at DESC NULLS LAST, activity_id""", ids)
    themes = {e["engagement_id"]: theme_name(e["theme"], e["fir_theme"]) for e in engagements}
    names, logs = current_names(session), logs_of(session, engagements)
    if entry := entry_of(session, this_year(), str(cuuid)):
        programmes = _listed_programmes(entry, engagements, names)
    else:
        members = [m for key in {str(cuuid), stewardship_company_id(session, cuuid)} for m in memberships.get(key, [])]
        programmes = _selected_programmes(session, cuuid, members, engagements)
    return {
        "programmes": programmes,
        "engagements": [
            _engagement(e, names, *(_of(rows, e["engagement_id"]) for rows in (objectives, commitments, transitions)), logs[e["engagement_id"]])
            for e in engagements],
        "contacts": [_contact(a, themes[a["engagement_id"]]) for a in activities],
    }
