"""Guideline checks, the preview of a guideline change, the audit list and the exports of the voting recommendations
(spec stewardiq-stewardos, slice 4). Reads only; `vote_shadow` holds the comparison with filed votes. The underscore
helpers imported from `vote_store` are shared on purpose: they read the same rows the evaluation reads."""

from __future__ import annotations

import csv
import io

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    StwCompanyModel,
    VoteItemModel,
    VoteMeetingModel,
    VoteProviderRecommendationModel,
    VoteRecommendationEventModel,
    VoteRecommendationModel,
)
from arp.domains.stewardiq.vote_store import _facts, _item_sort, _meeting, _row, item_text, meeting_context
from arp.stewardship import voting_rules
from arp.stewardship.style import load

# position -> (parameter, the value fires when it is `above` or `below` the limit; the responsiveness check compares 100 - value)
NUMERIC_CHECKS: dict[str, tuple[str, str]] = {
    "board.independence": ("min_independent_pct", "below"),
    "board.committee_independence": ("audit_min_independent_pct", "below"),
    "board.overboarding": ("max_mandates_non_executive", "above"),
    "board.attendance": ("min_attendance_pct", "below"),
    "board.gender_diversity": ("min_underrepresented_gender_pct", "below"),
    "board.responsiveness": ("dissent_threshold_pct", "dissent"),
    "pay.quantum": ("max_peer_percentile", "above"),
    "audit.non_audit_fees": ("max_non_audit_to_audit_ratio", "above"),
    "audit.auditor_tenure": ("max_auditor_tenure_years", "above"),
    "capital.share_issuance": ("max_without_preemption_pct", "above"),
}

CSV_HEADER = ("company", "meeting_date", "item_number", "text", "management_recommendation", "policy_direction",
              "final_direction", "status", "positions", "approved_by")  # fmt: skip


def _cell(value: str | None) -> str:
    """A text for a CSV cell; one that starts like a spreadsheet formula gets a leading quote so Excel shows it as text."""
    text = value or ""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class UnknownCheck(Exception):
    """The position has no numeric check."""


def rule_check(positions: list[dict], issue_id: str, value: float) -> dict:
    """Whether `value` fires the numeric check of `issue_id` under these positions (the active guidelines)."""
    if issue_id not in NUMERIC_CHECKS:
        raise UnknownCheck(f"No numeric check for '{issue_id}'")
    parameter, how = NUMERIC_CHECKS[issue_id]
    limit = next((p.get("parameters", {}).get(parameter) for p in positions if p["issue_id"] == issue_id), None)
    if limit is None:
        fires = None
    elif how == "below":
        fires = value < limit
    else:
        fires = (100 - value if how == "dissent" else value) > limit
    return {"issue_id": issue_id, "parameter": parameter, "limit": limit, "fires": fires}


def catalogue() -> dict:
    """The categories and issues of the policy catalogue, for grouping the positions of a guideline version and wording their parameters."""
    data = load("policy_issue_catalogue.json")
    return {"categories": data["categories"], "issues": [{k: i[k] for k in ("issue_id", "category", "title", "parameters")} for i in data["issues"]]}


def _outcomes(trace: list[dict]) -> dict[str, str]:
    """Outcome per rule (per position for a trace without rules)."""
    return {t.get("rule_id") or t["issue_id"]: t["outcome"] for t in trace}


def company_name(s: Session, meeting: VoteMeetingModel) -> str | None:
    company = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
    return company.name if company else meeting.issuer_name


def _meeting_inputs(s: Session, meeting_id: str) -> tuple[str | None, list[dict], voting_rules.MeetingContext]:
    """(company name, facts, context) of one meeting; looked up once per meeting."""
    meeting = _meeting(s, meeting_id)
    return company_name(s, meeting), _facts(s, meeting_id), meeting_context(s, meeting)


def preview(s: Session, active: dict, content: dict) -> dict:
    """Re-run the engine on the current facts of every recommendation that is not approved, under the active
    guidelines and under `content` (both full version contents); the items whose direction differs are `changed`."""
    changed, unchanged = [], 0
    q = (select(VoteRecommendationModel.meeting_id, VoteItemModel).join(VoteItemModel, VoteItemModel.item_id == VoteRecommendationModel.item_id)
         .where(VoteRecommendationModel.status != "approved").order_by(VoteRecommendationModel.item_id))  # fmt: skip
    inputs: dict[str, tuple[str | None, list[dict], voting_rules.MeetingContext]] = {}
    for meeting_id, item in s.execute(q).all():
        if meeting_id not in inputs:
            inputs[meeting_id] = _meeting_inputs(s, meeting_id)
        company, facts, context = inputs[meeting_id]
        before = voting_rules.evaluate_item(active, item_text(item), facts, context).evaluation
        after = voting_rules.evaluate_item(content, item_text(item), facts, context).evaluation
        if before.direction == after.direction:
            unchanged += 1
            continue
        old, new = _outcomes(before.trace), _outcomes(after.trace)
        ids = [t["issue_id"] for t in after.trace if t["outcome"] != "decided" and old.get(t.get("rule_id") or t["issue_id"]) != new[t.get("rule_id") or t["issue_id"]]]
        changed.append({"item_id": item.item_id, "company_name": company, "item_number": item.item_number, "description": item.description,
                        "from": before.direction, "to": after.direction, "issue_ids": ids})  # fmt: skip
    return {"changed": changed, "unchanged": unchanged}


def audit_events(s: Session, limit: int) -> list[dict]:
    """The newest events of the audit chain first."""
    q = select(VoteRecommendationEventModel).order_by(VoteRecommendationEventModel.event_id.desc()).limit(limit)
    return [{k: _row(e)[k] for k in ("event_id", "rec_id", "action", "actor", "at", "hash")} for e in s.scalars(q)]


def providers(s: Session) -> list[str]:
    return sorted(s.scalars(select(VoteProviderRecommendationModel.provider).distinct()))


def _positions(rec: dict) -> list[str]:
    return voting_rules.deciding_issue_ids(rec["trace"], rec["policy_direction"])


def export_csv(s: Session, meeting_id: str) -> str:
    """One row per item of the meeting, with its recommendation when it has one."""
    meeting = _meeting(s, meeting_id)
    name = company_name(s, meeting)
    recs = {r.item_id: _row(r) for r in s.scalars(select(VoteRecommendationModel).where(VoteRecommendationModel.meeting_id == meeting_id))}
    items = sorted((_row(i) for i in s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id))), key=_item_sort)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    day = meeting.meeting_date.date().isoformat() if meeting.meeting_date else ""
    for i in items:
        r = recs.get(i["item_id"])
        writer.writerow([_cell(name), day, i["item_number"] or "", _cell(i["description"]), i["management_recommendation"] or "",
                         r["policy_direction"] if r else "", r["final_direction"] if r else "", r["status"] if r else "",
                         ";".join(_positions(r)) if r else "", (r["approved_by"] if r else None) or ""])  # fmt: skip
    return out.getvalue()


def _reason(rec: dict, management: str | None) -> str | None:
    if management and rec["final_direction"] not in ("refer", management.lower()):
        return "against_management"
    if rec["override_by"]:
        return "override"
    if any(t["issue_id"] == "stewardship.engagement_escalation" and t["outcome"] == "fired" for t in rec["trace"]):
        return "engagement_escalation"
    return None


def significant_votes(s: Session, year: int | None) -> list[dict]:
    """Recommendations that go against management, were overridden, or fired the engagement escalation."""
    q = (select(VoteRecommendationModel, VoteItemModel, VoteMeetingModel)
         .join(VoteItemModel, VoteItemModel.item_id == VoteRecommendationModel.item_id)
         .join(VoteMeetingModel, VoteMeetingModel.meeting_id == VoteItemModel.meeting_id)
         .order_by(VoteMeetingModel.meeting_date, VoteMeetingModel.meeting_id))  # fmt: skip
    names = dict(s.execute(select(StwCompanyModel.company_id, StwCompanyModel.name)).all())
    out = []
    for rec, item, meeting in s.execute(q):
        if year is not None and (meeting.meeting_date is None or meeting.meeting_date.year != year):
            continue
        reason = _reason(_row(rec), item.management_recommendation)
        if reason:
            out.append({"item_id": item.item_id, "company_name": names.get(meeting.company_id) or meeting.issuer_name,
                        "meeting_date": meeting.meeting_date.date().isoformat() if meeting.meeting_date else None,
                        "item_number": item.item_number, "final_direction": rec.final_direction,
                        "management_recommendation": item.management_recommendation, "reason": reason})  # fmt: skip
    return sorted(out, key=lambda e: (e["meeting_date"] or "", _item_sort({"item_number": e["item_number"]})))
