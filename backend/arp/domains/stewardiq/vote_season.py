"""Shadow-season rules (spec stewardiq-stewardos, amendment 2026-12-13, slice 1b): the freeze hash, the readiness
deadline of a meeting, the date checks and the comparison of frozen recommendations with filed or provider votes.

Pure functions on plain values; `arp.domains.stewardiq.vote_shadow` reads and writes the rows. Refusals are
`VoteRefused` like in `vote_workflow`."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from arp.domains.stewardiq import vote_workflow as wf
from arp.domains.stewardiq.rbac import check_approval
from arp.domains.stewardiq.vote_workflow import MIN_REASON_CHARS, VoteRefused

CLASSES = ("factual_error", "policy_difference", "timing", "judgment")
TARGET_PCT = 95
BUSINESS_DAYS_BEFORE_CUTOFF = 2
_COMPARABLE = ("for", "against", "withhold", "abstain")
_FISCAL_PERIOD = re.compile(r"FY\d{4}")


# --- Freeze ------------------------------------------------------------------------------------------------------


def snapshot_sha256(snapshot: list[dict]) -> str:
    """SHA-256 of the canonical JSON of a freeze's snapshot (spec "Freeze routes")."""
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def is_frozen(latest: dict | None) -> bool:
    """A meeting is frozen when its latest freeze version has not been reopened."""
    return latest is not None and latest["reopened_at"] is None


def require_unfrozen(latest: dict | None) -> None:
    """The policy result of a frozen meeting cannot be recomputed."""
    if is_frozen(latest):
        raise VoteRefused(409, "Meeting is frozen")


def new_freeze(versions: list[dict], recs: list[dict], item_count: int, actor: str, now: datetime) -> dict:
    """The next freeze version of a meeting. `versions` are its stored freezes, oldest first; `recs` its recommendation
    rows (`item_count` items). The snapshot is every column of each row, sorted by `item_id`."""
    latest = versions[-1] if versions else None
    if is_frozen(latest):
        raise VoteRefused(409, "Meeting is already frozen")
    if not recs or len(recs) < item_count:
        raise VoteRefused(409, "Evaluate every item before freezing")
    snapshot = [wf.row_json(r) for r in sorted(recs, key=lambda r: r["item_id"])]
    return {
        "version": latest["version"] + 1 if latest else 1, "frozen_at": now, "frozen_by": actor,
        "policy_version": max(r["policy_version"] for r in recs), "snapshot": snapshot, "sha256": snapshot_sha256(snapshot),
        "change_reason": latest["reopen_reason"] if latest else None, "reopened_at": None, "reopened_by": None, "reopen_reason": None,
    }  # fmt: skip


def reopen_latest(latest: dict | None, reason: str | None, actor: str, now: datetime) -> dict:
    """The latest freeze version marked reopened; only a frozen meeting can be reopened."""
    reason = check_reason(reason)
    if not is_frozen(latest):
        raise VoteRefused(409, "Meeting is not frozen")
    return {**latest, "reopened_at": now, "reopened_by": actor, "reopen_reason": reason}


def check_reason(reason: str | None) -> str:
    text = (reason or "").strip()
    if len(text) < MIN_REASON_CHARS:
        raise VoteRefused(422, f"reason needs at least {MIN_REASON_CHARS} characters")
    return text


def check_fiscal_period(key: str, period: str | None, *, required: bool) -> None:
    """The `fiscal_period` of a fact: optional, but `FY<yyyy>` when given and required for the fee facts."""
    if period is None:
        if required:
            raise VoteRefused(422, f"fiscal_period is required for {key}")
    elif not _FISCAL_PERIOD.fullmatch(period):
        raise VoteRefused(422, "fiscal_period must look like FY2025")


# --- Dates -------------------------------------------------------------------------------------------------------


def zone(name: str | None) -> tzinfo:
    """The time zone of a market (UTC for none); an unknown name is a 422."""
    if not name:
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise VoteRefused(422, f"Unknown time zone '{name}'") from None


def ready_by(cutoff_at: datetime, market_tz: str | None) -> datetime:
    """`cutoff_at` counted back two business days (Monday to Friday) in the market's time zone, at the same local time of
    day, in UTC. No holiday calendar exists, so only weekends are skipped."""
    tz = zone(market_tz)
    local = cutoff_at.astimezone(tz)
    day, left = local.date(), BUSINESS_DAYS_BEFORE_CUTOFF
    while left:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return datetime.combine(day, local.timetz().replace(tzinfo=None), tz).astimezone(UTC)


def check_dates(meeting_date: datetime | None, record_date: date | None, cutoff_at: datetime | None, market_tz: str | None) -> None:
    """Both dates lie before 00:00 of the meeting date in the market's time zone."""
    tz = zone(market_tz)
    if meeting_date is None:
        return
    start = datetime.combine(meeting_date.astimezone(UTC).date(), time.min, tz)
    if record_date is not None and record_date >= start.date():
        raise VoteRefused(422, "record_date must be before the meeting date")
    if cutoff_at is not None and cutoff_at >= start:
        raise VoteRefused(422, "cutoff_at must be before the meeting date")


# --- Readiness ---------------------------------------------------------------------------------------------------


def readiness(meetings: list[dict], now: datetime) -> dict:
    """Share of ready-in-time items over the meetings whose `ready_by` has passed (A6). A meeting carries `ready_by`
    and `items`, each with `created_at`, `status`, `approved_at` and `policy_direction` (None without a recommendation).
    An item whose first recommendation came after `ready_by` is late: counted in `late` and in nothing else."""
    due = [m for m in meetings if m["ready_by"] <= now]
    out = {"meetings": len(due), "items": 0, "ready": 0, "late": 0, "automatic": {"items": 0, "ready": 0}, "specialist": {"items": 0, "ready": 0}}
    for meeting in due:
        for item in meeting["items"]:
            if item["created_at"] is not None and item["created_at"] > meeting["ready_by"]:
                out["late"] += 1
                continue
            on_time = item["status"] == "approved" and item["approved_at"] <= meeting["ready_by"]
            group = out["specialist" if item["policy_direction"] in (None, "refer") else "automatic"]
            for counts in (out, group):
                counts["items"] += 1
                counts["ready"] += on_time
    out["ready_pct"] = round(out["ready"] / out["items"] * 100, 1) if out["items"] else None
    return {**out, "target_pct": TARGET_PCT}


# --- Comparison --------------------------------------------------------------------------------------------------


def compared_value(values: list[str | None]) -> str | None:
    """The one value an item counts with, or None: only for, against, withhold and abstain count, withhold as against;
    the item counts when exactly one distinct value is left."""
    distinct = {"against" if v == "withhold" else v for v in values if v in _COMPARABLE}
    return distinct.pop() if len(distinct) == 1 else None


def compare(items: list[dict]) -> dict:
    """Agreement of frozen recommendations with a compared source. Each item carries `policy` (the snapshot's
    `policy_direction`), `filed` (see `compared_value`, None when it does not count) and `class` (the decided class or
    None). `abstain` never agrees, because a policy direction is never `abstain`."""
    counted = [i for i in items if i["filed"] is not None]
    checked = [i for i in counted if i["policy"] != "refer"]
    disagree = [i for i in checked if i["filed"] != i["policy"]]
    by_class = dict.fromkeys((*CLASSES, "open"), 0)
    for i in disagree:
        by_class[i["class"] or "open"] += 1
    agreement = round((len(checked) - len(disagree)) / len(checked) * 100, 1) if checked else None
    return {"checked": len(checked), "agreement_pct": agreement, "not_checkable": len(counted) - len(checked),
            "disagreements": disagree, "by_class": by_class}  # fmt: skip


def class_status(row: dict | None) -> str:
    return "open" if row is None else "decided" if row["decided_class"] else "proposed"


def check_class(value: str) -> None:
    if value not in CLASSES:
        raise VoteRefused(422, "class must be factual_error, policy_difference, timing or judgment")


def decide_class(row: dict | None, subject: str, cls: str, reason: str | None, actor: str, role: str, now: datetime, approves_own: bool = False) -> dict:
    """A proposed class decided by an approver who did not propose it; a decided class is final. `row` is the proposal
    of the meeting's latest freeze version, None when there is none; `subject` names it in the refusal ("M1-1 against npx")."""
    check_class(cls)
    reason = check_reason(reason)
    check_approval(authors=[row["proposed_by"]] if row else [], approver_id=actor, approver_role=role, action="decide disagreement class", approves_own=approves_own)
    if row is None:
        raise VoteRefused(409, f"No class proposed for {subject}")
    if row["decided_class"]:
        raise VoteRefused(409, "Disagreement class already decided")
    return {**row, "decided_class": cls, "decided_by": actor, "decided_at": now, "decision_reason": reason}


def ledger_line(rows: int, accepted: int, by_reason: dict[str, int]) -> str:
    """"rows 7: accepted 4, quarantined 3 (no_item 1, ...)" for an N-PX or provider ledger; zero counts are left out."""
    shown = ", ".join(f"{reason} {n}" for reason, n in by_reason.items() if n)
    return f"rows {rows}: accepted {accepted}, quarantined {rows - accepted}" + (f" ({shown})" if shown else "")
