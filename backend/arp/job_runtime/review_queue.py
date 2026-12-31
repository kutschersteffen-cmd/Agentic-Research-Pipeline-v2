from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from weakref import WeakKeyDictionary

from arp.core.auth import Principal, is_author, needs_second_person
from arp.core.review_state import (  # noqa: F401
    FINAL_STATES,
    PUBLIC_KEYS,
    ItemState,
    _kind,
    _num,
    _value,
    agrees,
    cosign_rule,
    item_state,
    live_rows,
    same_value,
)
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, RunManifest, now_iso
from arp.schemas.review import ReviewDecision


def queue_for_review(
    run_store: RunStore, run_id: str, item_key: str, payload: dict, *, company: CompanyRef | None = None
) -> None:
    """Append a flagged item (low confidence, ungrounded citation, uncertain
    verdict) to the run's review queue for human sign-off. Never silently
    dropped and never silently included in the trusted output. `company`
    ties the item to its company (item keys cannot: extraction keys lead
    with the issuer key); a payload's own `company_id` wins.
    """
    row = {"item_key": item_key, "queued_at": now_iso(), **payload}
    if company is not None:
        row.setdefault("company_id", company.company_id)
    run_store.append_review_item(run_id, row)


def record_review_decision(
    run_store: RunStore,
    run_id: str,
    item_key: str,
    decision: str,
    reviewer: str | None,
    edited_value: dict | None,
    comment: str | None = None,
    *,
    principal: Principal | None = None,
) -> None:
    """decision: 'approve' | 'edit' | 'reject' | 'escalate'. Decisions are appended, never
    mutated in place, so the review queue keeps a full audit trail; the
    latest decision per item_key wins when results are materialized.

    item_key granularity is entirely up to the caller -- the Theme Builder
    keys at "{company_id}:{activity_id}", the Extraction Engine's per-field
    review keys at "{issuer_key}:{field_id}:{period}" (older runs: bare
    company_id); this function has no opinion
    on it. `comment` is a trailing optional kwarg specifically so existing
    positional call sites (e.g. themes.py) keep working unmodified.
    """
    if principal is not None:
        reviewer = principal.name
    row = {
        "item_key": item_key,
        "decision": decision,
        "reviewer": reviewer,
        "user_id": principal.user_id if principal else None,
        "role": principal.role if principal else None,
        "edited_value": edited_value,
        "comment": comment,
        "decided_at": now_iso(),
    }
    run_store.append_decision_row(run_id, row)


def live_decisions(run_store: RunStore, run_id: str) -> dict[str, list[dict]]:
    """The run's decision rows by item, oldest first, without the ones a person took back; an item with none left is absent."""
    rows: dict[str, list[dict]] = defaultdict(list)
    for row in run_store.read_decisions(run_id):
        if row.get("item_key"):  # a run log's own rows have none
            rows[row["item_key"]].append(row)
    return {key: live for key, of_item in rows.items() if (live := live_rows(of_item))}


def latest_decisions(run_store: RunStore, run_id: str) -> dict[str, dict]:
    return {key: rows[-1] for key, rows in live_decisions(run_store, run_id).items()}


ESTIMATE_OF_TIER = {"High": "pure_play", "Medium": "significant", "Low": "minor", "None": "none"}


def apply_review(match: dict, decision: dict | None) -> None:
    """A reviewer's decision on a match: a rejection takes the match out (no exposure), a correction sets the tier the reviewer chose (and the verdict with it: None excludes, any other tier includes)."""
    if decision is None:
        return
    match["review_decision"] = decision["decision"]
    match.setdefault("proposed_estimate", match.get("exposure_estimate"))  # what the model found, before a rejection or an edit changes it
    if decision["decision"] != "escalate":  # an escalation decides nothing: an audited override keeps standing
        match["decided_at"] = decision.get("decided_at")  # so a later audited override in a workspace can still win
        match["decided_by"], match["decision_comment"] = decision.get("reviewer"), decision.get("comment")
    if decision["decision"] == "reject":
        match["exposure_estimate"] = "none"
        match["verdict"] = "exclude"
    elif decision["decision"] == "edit":
        tier = (decision.get("edited_value") or {}).get("value")
        if tier in ESTIMATE_OF_TIER:
            match["exposure_estimate"] = ESTIMATE_OF_TIER[tier]
            match["verdict"] = "exclude" if tier == "None" else "include"  # exposure, layers and the sync key on the verdict


def decided_results(run_store: RunStore, run_id: str) -> list[dict]:
    """A theme run's stored result rows with the reviewers' latest decisions applied to their matches."""
    rows = run_store.read_results(run_id)
    decisions = latest_decisions(run_store, run_id)
    if decisions:
        for row in rows:
            for m in row.get("company_matches") or []:
                apply_review(m, decisions.get(f"{m.get('company_id')}:{m.get('activity_id')}"))
    return rows


def decision_history(run_store: RunStore, run_id: str, item_key: str) -> list[dict]:
    """Every decision ever recorded for item_key, oldest first -- the full
    audit trail that latest_decisions() collapses to just the last row.
    """
    rows = run_store.read_decisions(run_id)
    return [r for r in rows if r["item_key"] == item_key]


def get_review_queue(run_store: RunStore, run_id: str) -> dict:
    rows = run_store.read_review_queue(run_id)
    decisions = latest_decisions(run_store, run_id)
    pending = [r for r in rows if r["item_key"] not in decisions]
    decided = [{"item": r, "decision": decisions[r["item_key"]]} for r in rows if r["item_key"] in decisions]
    return {"pending": pending, "decided": decided}


def record_cosign(run_store: RunStore, run_id: str, item_key: str, principal: Principal) -> None:
    """Second sign-off on the latest decision for item_key. Bound to that
    decision's decided_at, so any later decision invalidates it."""
    decision = latest_decisions(run_store, run_id).get(item_key)
    if decision is None:
        raise ValueError("nothing to co-sign")
    if decision.get("step"):
        raise ValueError("use a second review")
    if needs_second_person(principal.user_id, [decision.get("user_id")], principal.approves_own):  # legacy rows lack user_id: allowed
        raise ValueError("co-sign must be a different person")
    run_store.append_cosign(
        run_id,
        {
            "item_key": item_key,
            "user_id": principal.user_id,
            "name": principal.name,
            "role": principal.role,
            "decision_decided_at": decision["decided_at"],
            "cosigned_at": now_iso(),
        },
    )


def item_states(run_store: RunStore, run_id: str) -> dict[str, ItemState]:
    """Every decided item's state, under the run type's co-sign rule."""
    manifest = run_store.load_manifest(run_id)
    return states_from_rows(
        manifest.run_type if manifest else "", run_store.read_decisions(run_id), run_store.read_cosigns(run_id)
    )


def states_from_rows(run_type: str, decisions: list[dict], cosigns: list[dict]) -> dict[str, ItemState]:
    """`item_states` for rows already read."""
    cosign_required = cosign_rule(run_type)
    rows: dict[str, list[dict]] = defaultdict(list)
    for r in decisions:
        rows[r["item_key"]].append(r)
    signed: dict[str, set[str]] = defaultdict(set)
    for c in cosigns:
        signed[c["item_key"]].add(c["decision_decided_at"])
    return {k: item_state(v, cosigned_at=signed[k], cosign_required=cosign_required) for k, v in rows.items()}


_states: WeakKeyDictionary[RunStore, dict[str, tuple[tuple, dict[str, ItemState]]]] = WeakKeyDictionary()  # store -> run id -> (stamp, states); about 3 kB a decision


def states_of_runs(run_store: RunStore, runs: list[RunManifest]) -> dict[str, dict[str, ItemState]]:
    """`item_states` of many runs; a run's decisions are read again only when one was added. Shared by all readers: never change them.
    The stamp is read before the rows, so a row added in between is at most kept under the older stamp and read again next time."""
    stamps = run_store.decision_stamps([m.run_id for m in runs])
    kept = _states.get(run_store, {})
    out = {m.run_id: kept[m.run_id][1] for m in runs if m.run_id in kept and kept[m.run_id][0] == stamps[m.run_id]}
    changed = [m for m in runs if m.run_id not in out]
    rows = run_store.read_decision_rows([m.run_id for m in changed])
    out |= {m.run_id: states_from_rows(m.run_type, *rows[m.run_id]) for m in changed}
    if changed:  # requests run in threads: swap in a new dict, never change one that another thread reads
        _states[run_store] = _states.get(run_store, {}) | {m.run_id: (stamps[m.run_id], out[m.run_id]) for m in changed}
    return out


def states_of_run(run_store: RunStore, run_id: str) -> dict[str, ItemState]:
    """`item_states`, shared like `states_of_runs`; whoever holds the run's lock reads the rows, with its own uncommitted ones."""
    manifest = None if run_store.is_locked_here(run_id) else run_store.load_manifest(run_id)
    return states_of_runs(run_store, [manifest])[run_id] if manifest else item_states(run_store, run_id)


def effective_decisions(run_store: RunStore, run_id: str) -> dict[str, dict]:
    """The effective row of every item in a final state; a `correct` row also carries
    `edited_value` so existing readers keep working."""
    out = {}
    for k, s in item_states(run_store, run_id).items():
        if s.state in FINAL_STATES:
            row = s.effective
            # legacy record_review_decision rows carry only `edited_value` (issue #406)
            out[k] = {**row, "edited_value": row.get("corrected_value") or row.get("edited_value")} if row.get("decision") == "correct" else row
    return out


def append_decision(run_store: RunStore, run_id: str, d: ReviewDecision) -> None:
    run_store.append_decision_row(run_id, d.model_dump(mode="json"))


def public_decision(row: dict, principal: Principal | None) -> dict:
    """What clients may see of a decision row: never `user_id`, never `reviewer`. A copy: the row may be a shared one."""
    return {k: deepcopy(row.get(k)) for k in PUBLIC_KEYS} | {"mine": principal is not None and row.get("user_id") == principal.user_id}


def blind_for(s: ItemState, principal: Principal, *, high_risk: bool) -> bool:
    return (
        high_risk
        and s.state == "first_done"
        and principal.role != "approver"
        and not is_author(principal.user_id, [s.first.get("user_id")])
    )
