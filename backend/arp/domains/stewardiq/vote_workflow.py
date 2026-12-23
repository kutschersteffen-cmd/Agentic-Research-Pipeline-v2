"""Sign-off on a vote recommendation (spec stewardiq-stewardos, slice 1): which status follows which action, who may
approve, and the hash chain behind the audit trail.

Pure functions on plain dicts: a recommendation is one `vote_recommendations` row, an event one
`vote_recommendation_events` row. `arp.domains.stewardiq.vote_store` reads and writes them. Refusals are
`VoteRefused` (the router maps `status` to the HTTP code) or `ApprovalRefused` (a 403 from the four-eyes rule)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from arp.domains.stewardiq.rbac import check_approval
from arp.stewardship.voting import DIRECTIONS, Evaluation

GENESIS = "GENESIS"
MIN_REASON_CHARS = 20
OPEN_STATUSES = ("evaluated", "refer", "override_requested")
FINAL = "Approved recommendations are final"


class VoteRefused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


# --- Statuses ----------------------------------------------------------------------------------------------------


def _policy_status(direction: str) -> str:
    return "refer" if direction == "refer" else "evaluated"


def after_evaluation(existing: dict | None, evaluation: Evaluation, item: dict, policy_version: int, actor: str,
                     now: datetime) -> tuple[str, dict | None]:  # fmt: skip
    """(outcome, new row): outcome is `evaluated` (row created or changed), `unchanged`, `skipped_approved` or
    `skipped_override`. `item` carries `rec_id`, `item_id`, `meeting_id`, `item_kind` and `director_name`."""
    if existing and existing["status"] == "approved":
        return "skipped_approved", None
    if existing and existing["status"] == "override_requested":
        return "skipped_override", None
    fresh = {
        "item_kind": item["item_kind"], "director_name": item["director_name"], "policy_version": policy_version,
        "policy_direction": evaluation.direction, "final_direction": evaluation.direction,
        "status": _policy_status(evaluation.direction), "trace": evaluation.trace,
    }  # fmt: skip
    if existing and all(existing[k] == v for k, v in fresh.items()):
        return "unchanged", None
    base = existing or {
        "rec_id": item["rec_id"], "item_id": item["item_id"], "meeting_id": item["meeting_id"], "override_by": None,
        "override_reason": None, "approved_by": None, "approved_at": None, "created_at": now,
    }  # fmt: skip
    return "evaluated", {**base, **fresh, "evaluated_by": actor, "updated_at": now}


def request_override(rec: dict, direction: str, reason: str, actor: str, now: datetime) -> dict:
    if rec["status"] == "approved":
        raise VoteRefused(409, FINAL)
    if direction not in DIRECTIONS:
        raise VoteRefused(422, f"direction must be one of {', '.join(DIRECTIONS)}")
    if len(reason.strip()) < MIN_REASON_CHARS:
        raise VoteRefused(422, f"An override needs a reason of at least {MIN_REASON_CHARS} characters")
    return {**rec, "status": "override_requested", "final_direction": direction, "override_by": actor,
            "override_reason": reason.strip(), "updated_at": now}  # fmt: skip


def reject_override(rec: dict, actor: str, role: str, now: datetime, approves_own: bool = False) -> dict:
    check_approval(authors=[rec["override_by"] or ""], approver_id=actor, approver_role=role, action="reject override", approves_own=approves_own)
    if rec["status"] != "override_requested":
        raise VoteRefused(409, "No override is waiting on this recommendation")
    return _without_override(rec, now)


def _without_override(rec: dict, now: datetime) -> dict:
    return {**rec, "status": _policy_status(rec["policy_direction"]), "final_direction": rec["policy_direction"],
            "override_by": None, "override_reason": None, "updated_at": now}  # fmt: skip


def withdraw_override(rec: dict, actor: str, now: datetime) -> dict:
    """The person who requested the override takes the request back."""
    if rec["status"] != "override_requested" or rec["override_by"] != actor:
        raise VoteRefused(409, "No override of yours is waiting on this recommendation")
    return _without_override(rec, now)


def reopen_override(rec: dict, last_event: dict | None, actor: str, now: datetime) -> dict:
    """Takes back the rejection of an override: only the person who rejected it, and only while nothing happened since."""
    if last_event is None or last_event["action"] != "reject_override" or row_json(rec) != last_event["after"]:
        raise VoteRefused(409, "")
    if last_event["actor"] != actor:
        raise VoteRefused(403, "Only the person who decided this can open it again")
    before = last_event["before"]
    return {**rec, **{k: before[k] for k in ("status", "final_direction", "override_by", "override_reason")}, "updated_at": now}


def approve(rec: dict, actor: str, role: str, now: datetime, approves_own: bool = False) -> dict:
    authors = [rec["evaluated_by"] or "", rec["override_by"] or ""]
    approver = check_approval(authors=authors, approver_id=actor, approver_role=role, action="approve vote recommendation", approves_own=approves_own)
    if rec["status"] == "approved":
        raise VoteRefused(409, FINAL)
    if rec["status"] == "refer":
        raise VoteRefused(409, "A refer recommendation needs an override first")
    return {**rec, "status": "approved", "approved_by": approver, "approved_at": now, "updated_at": now}


# --- Audit chain -------------------------------------------------------------------------------------------------


def _iso(value: Any) -> Any:
    return value.astimezone(UTC).isoformat() if isinstance(value, datetime) else value


def row_json(row: dict | None) -> dict | None:
    """The row as stored in an event's `before` / `after`: timestamps as ISO 8601 UTC."""
    return None if row is None else {k: _iso(v) for k, v in row.items()}


def event_digest(event: dict) -> str:
    """SHA-256 of the canonical JSON of every column of the event except `hash`."""
    body = {k: _iso(v) for k, v in event.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def make_event(prev: dict | None, event_id: int, rec_id: str, action: str, actor: str, actor_role: str, at: datetime,
               before: dict | None, after: dict) -> dict:  # fmt: skip
    """The next event of the chain; `prev` is the event with the next lower id (None for the first)."""
    event = {
        "event_id": event_id, "rec_id": rec_id, "action": action, "actor": actor, "actor_role": actor_role, "at": at,
        "before": row_json(before), "after": row_json(after), "prev_hash": prev["hash"] if prev else GENESIS,
    }  # fmt: skip
    return {**event, "hash": event_digest(event)}


def broken_events(events: list[dict]) -> list[int]:
    """Ids of the events whose hash does not match their columns or whose `prev_hash` is not the stored hash of the
    event before them (a changed, removed or reordered event)."""
    broken, prev_hash = [], GENESIS
    for event in sorted(events, key=lambda e: e["event_id"]):
        if event["prev_hash"] != prev_hash or event["hash"] != event_digest(event):
            broken.append(event["event_id"])
        prev_hash = event["hash"]
    return broken
