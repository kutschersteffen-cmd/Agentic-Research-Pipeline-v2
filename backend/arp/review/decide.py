"""One reviewer decision on one workbench item (E53, E54): kind rules, a server-grounded
correction citation, the second-reviewer rules, under the run lock and the context etag."""

from __future__ import annotations

import logging
import math
from datetime import date
from hashlib import sha256
from typing import TYPE_CHECKING

from arp.checks.numeric import NUMERIC_TYPES, candidates, parse_number
from arp.config import Settings
from arp.core.auth import ROLE_RANK, is_author, needs_second_person
from arp.core.computed_inputs import INPUT_CHANGED, changed_inputs
from arp.core.review_state import REOPEN
from arp.core.whole_numbers import spaced_thousands
from arp.db.runs import RunStore
from arp.discovery.review import apply_decision
from arp.grounding import ground_citations
from arp.job_runtime.history import PriorValue, last_decided_before
from arp.job_runtime.review_queue import FINAL_STATES, agrees, append_decision, effective_decisions, same_value
from arp.platform.hooks import barrier_rating, request_calculations
from arp.review.context import _state, _text, build_context, write_snapshot
from arp.review.items import get_item
from arp.review.quality import drop_confirmed_correction, record_confirmed_correction
from arp.schemas.common import Citation, SourceDocument, now_iso
from arp.schemas.issuer import lei_is_valid, normalise_lei
from arp.schemas.review import (
    BulkAcceptRequest,
    BulkItem,
    DecisionReason,
    ItemDecisionRequest,
    ReviewDecision,
    input_item_key,
)
from arp.schemas.transition_barrier import BARRIER_RUN_TYPE
from arp.storage.document_store import DocumentContentStore

if TYPE_CHECKING:
    from arp.core.auth import Principal

logger = logging.getLogger(__name__)

_ALL = {"approve", "correct", "reject", "escalate"}
ALLOWED = {
    "value": _ALL, "restatement_candidate": _ALL, "identity": _ALL, "sector_code": _ALL, "security": _ALL,
    "quarantined_document": {"approve", "reject", "escalate"},
    "other": {"approve", "reject", "escalate"},  # an extraction PreStepFailed report only
    "barrier_cell": {"approve", "reject", "escalate"},
    "discovered_document": {"approve", "reject", "escalate"},
    "no_documents": {"approve", "escalate"},
    "conflict": {"approve", "reject", "escalate"},  # approve: accept new; reject: keep accepted
}
CORRECTED_KEYS = {
    "value": {"value", "unit", "period_end"},
    "restatement_candidate": {"value", "unit", "period_end"},
    "identity": {"value", "resolved_website", "resolved_cik", "resolved_lei"},
    "sector_code": {"isic_code"},
    "security": {"value"},
}
_REQUIRED_KEY = {"value": "value", "restatement_candidate": "value", "sector_code": "isic_code", "security": "value"}


def _is_date(v) -> bool:
    """A real calendar date as YYYY-MM-DD (not 2025-02-30, nor the basic or week forms `fromisoformat` also reads)."""
    try:
        return len(str(v)) == 10 and bool(date.fromisoformat(str(v)))
    except ValueError:
        return False


ENTERED_FACT = "you entered a fact this result uses"
STALE_RESULT = "the cell's rating changed since this result; derive again"
FINAL_ITEM = "this item is final; derive the cell again"
CHANGED = "this item changed since you loaded it; reload"
NO_TEXT = "source text unavailable"
NOT_IN_SOURCE = "correction citation is not in the source text"
NOT_IN_QUOTE = "corrected number not in the cited text"


class DecisionError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def sampled(item_key: str, rate: float) -> bool:
    return int(sha256(item_key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < rate


def second_review_reasons(
    decision: str, *, kind: str, item_key: str, high_risk: bool, first_audit_passed: bool | None,
    current_value, corrected_value, prior: PriorValue | None, sample_rate: float, changes_final: bool = False,
) -> list[str]:
    """`changes_final`: the decision would overturn this item's own final outcome in this run."""
    if decision == "escalate":
        return []
    changes_prior = prior is not None and (
        decision == "reject"
        or (decision == "approve" and not same_value(prior.value, current_value))
        or (decision == "correct" and not same_value(prior.value, corrected_value["value"]))
    )
    rules = [
        ("correction", decision == "correct"),
        ("high_risk", high_risk),
        ("published_change", kind == "restatement_candidate" or changes_prior or changes_final),
        ("first_audit_pending", first_audit_passed is False),
        ("sample", decision == "approve" and sampled(item_key, sample_rate)),
    ]
    return [name for name, hit in rules if hit]


def ground_correction(
    citation: Citation, bundle: dict, *, content_store: DocumentContentStore | None, data_type: str | None, corrected_value,
    fuzzy_threshold: float = 0.92,
) -> Citation:
    """Grounds the reviewer's citation against the stored text of one of the item's documents.
    Whatever offsets or span the client sent are discarded by `ground_citations`."""
    doc = next((d for d in bundle["documents"] if d["doc_id"] == citation.doc_id), None)
    if doc is None:
        raise DecisionError(422, "correction citation must cite one of this item's documents")
    text = _text(content_store, doc)
    if text is None:
        raise DecisionError(422, NO_TEXT)
    source = SourceDocument(
        doc_id=doc["doc_id"], company_id=doc.get("company_id") or "", doc_type=doc.get("doc_type") or citation.doc_type,
        title=doc.get("title") or "", full_text=text.full_text, page_breaks=text.page_breaks, table_spans=text.table_spans,
        content_key=doc["content_key"], parser_version=doc["parser_version"], local_path=doc.get("source_filename"),
    )
    [grounded] = ground_citations([citation], {source.doc_id: source}, fuzzy_threshold)
    if not grounded.grounded:
        raise DecisionError(422, NOT_IN_SOURCE)
    if data_type in NUMERIC_TYPES:
        want = parse_number(str(corrected_value["value"]))
        if want is None or not any(math.isclose(abs(want), abs(n), rel_tol=1e-9) for n in candidates(grounded.span_text, spaced_thousands(text.full_text))):
            raise DecisionError(422, NOT_IN_QUOTE)
    return grounded


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_kind(kind: str, req: ItemDecisionRequest, principal: Principal) -> None:
    if req.decision not in ALLOWED[kind]:
        raise DecisionError(422, f"{req.decision} is not a decision for a {kind} item")
    if kind == "quarantined_document" and req.decision == "approve" and ROLE_RANK[principal.role] < ROLE_RANK["approver"]:
        raise DecisionError(403, "releasing a held document needs an approver")
    if req.decision != "correct":
        return
    keys = set(req.corrected_value)
    if keys - CORRECTED_KEYS[kind]:
        raise DecisionError(422, f"corrected_value may only hold {sorted(CORRECTED_KEYS[kind])}")
    if kind in _REQUIRED_KEY and _REQUIRED_KEY[kind] not in keys:
        raise DecisionError(422, f"corrected_value needs {_REQUIRED_KEY[kind]!r}")
    if kind in ("value", "restatement_candidate") and req.correction_citation is None:
        raise DecisionError(422, "a correction needs a citation")
    if "period_end" in keys and req.corrected_value["period_end"] is not None and not _is_date(req.corrected_value["period_end"]):
        raise DecisionError(422, "period_end must be a real ISO date (YYYY-MM-DD)")  # the published_facts column refuses anything else
    if kind == "identity" and not any(req.corrected_value.get(k) for k in ("resolved_website", "resolved_cik", "resolved_lei")):
        raise DecisionError(422, "an identity correction needs resolved_website, resolved_cik or resolved_lei")
    if kind == "identity" and req.corrected_value.get("resolved_lei") is not None and not lei_is_valid(
        normalise_lei(str(req.corrected_value["resolved_lei"]))
    ):
        raise DecisionError(422, "an identity correction needs a valid LEI")
    if kind == "security" and not lei_is_valid(normalise_lei(str(req.corrected_value["value"] or ""))):
        raise DecisionError(422, "a security correction needs a valid LEI")
    if kind in ("identity", "sector_code", "security") and not (req.comment or "").strip():
        raise DecisionError(422, "a correction needs a comment naming its source")


def _step(s, req: ItemDecisionRequest, principal: Principal, *, rating_change: bool = False) -> str:
    approver = ROLE_RANK[principal.role] >= ROLE_RANK["approver"]
    if s.state == "first_done":
        if is_author(principal.user_id, [s.first.get("user_id")]):
            if principal.approves_own:
                return "first"  # nobody else will confirm it: decide it again, now for good
            raise DecisionError(409, "second review must be a different person")
        if rating_change and not approver:
            raise DecisionError(403, "a rating change is confirmed by an approver")
        return "second"
    if s.state == "disagreed":
        if not approver:
            raise DecisionError(403, "a disagreement is resolved by an approver")
        if needs_second_person(principal.user_id, [s.first.get("user_id"), s.second.get("user_id")], principal.approves_own):
            raise DecisionError(409, "the resolver must not be a reviewer of this item")
        if req.decision == "escalate":
            raise DecisionError(422, "a disagreement is resolved, not escalated")
        return "resolution"
    if s.state == "pending" and s.escalated and not approver:
        raise DecisionError(403, "an escalated item is decided by an approver")
    if s.state in FINAL_STATES and s.effective.get("step") == "resolution" and not approver:
        raise DecisionError(403, "an item resolved by an approver is decided again by an approver")
    return "first"  # pending, second_done or final: a new round


def _barrier_refused(run_store: RunStore, payload: dict, state: str, decision: str) -> str | None:
    """A final barrier item is never decided again, and an approve only ratifies a result
    derived from the cell's current rating: otherwise one person could undo a two-person change."""
    if state in FINAL_STATES:
        return FINAL_ITEM
    if decision != "approve" or payload["kind"] not in ("changed", "unchanged"):
        return None
    # shortcut: a full Ratings pass per approve (twice per bulk item); share one per bulk call if bulk accept gets slow
    current = barrier_rating(payload["code"], payload["region"], run_store)
    return STALE_RESULT if payload["current"] != current else None


def decide(
    run_store: RunStore, run_id: str, item_key: str, req: ItemDecisionRequest, principal: Principal, *,
    settings: Settings, content_store: DocumentContentStore | None,
) -> dict:
    with run_store.lock(run_id):
        out = _decide_locked(run_store, run_id, item_key, req, principal, settings=settings, content_store=content_store)
    if out["state"] in FINAL_STATES:
        request_calculations(run_store, run_id, settings)  # after the lock: the decision is committed when a worker reads it
    return out


def _ground_correction_if_needed(
    req: ItemDecisionRequest, bundle: dict, field: dict, current, *,
    content_store: DocumentContentStore | None, fuzzy_threshold: float,
) -> Citation | None:
    if req.decision != "correct" or req.correction_citation is None:
        return None
    data_type = field.get("data_type")
    if data_type is None and any(_is_number(v) for v in (current, req.corrected_value.get("value"))):
        data_type = "number"  # no field definition (an old run): judge by the value itself
    return ground_correction(
        req.correction_citation, bundle, content_store=content_store, data_type=data_type,
        corrected_value=req.corrected_value, fuzzy_threshold=fuzzy_threshold,
    )


def _second_reasons_for_decision(
    run_store: RunStore, run_id: str, item_key: str, item, req: ItemDecisionRequest, s, step: str,
    field: dict, current, *, sample_rate: float, extra_reasons: tuple[str, ...],
) -> list[str]:
    kind = item.kind.value
    reasons: list[str] = []
    if step == "first" and kind != "other":  # a failure report keeps the legacy single decision
        prior = None
        if kind in ("value", "restatement_candidate"):
            key = item.payload["item_key"] if kind == "restatement_candidate" else item_key
            prior = last_decided_before(run_store, run_id, key)
        reasons = second_review_reasons(
            req.decision, kind=kind, item_key=item_key, high_risk=item.high_risk,
            first_audit_passed=field.get("first_audit_passed"), current_value=current,
            corrected_value=req.corrected_value, prior=prior, sample_rate=sample_rate,
            changes_final=s.state in FINAL_STATES and not agrees(s.effective, req.model_dump()),
        )
        # Accepting a new value over one a person approved or edited needs a second approver (owner, 2026-11-11);
        # keeping the accepted value, or replacing an auto-accepted one, changes no human decision.
        accepted_by = (item.payload.get("accepted") or {}).get("status") if kind == "conflict" else None
        if req.decision == "approve" and accepted_by in ("approved", "edited") and "published_change" not in reasons:
            reasons.insert(0, "published_change")
        if kind == "barrier_cell" and req.decision == "approve" and item.payload["kind"] == "changed" and "published_change" not in reasons:
            reasons.insert(0, "published_change")  # a rating change; an unchanged result only follows the sampling
    reasons += [r for r in extra_reasons if r not in reasons]
    return reasons


def _normalise_corrected(kind: str, req: ItemDecisionRequest):
    corrected = req.corrected_value
    if kind == "security" and req.decision == "correct":
        return {"value": normalise_lei(str(corrected["value"]))}  # a case-only difference is agreement
    if kind == "identity" and req.decision == "correct" and corrected.get("resolved_lei") is not None:
        return {**corrected, "resolved_lei": normalise_lei(str(corrected["resolved_lei"]))}
    return corrected


def _run_post_decision_hooks(
    settings: Settings, run_id: str, item_key: str, item, s, after, step: str, bundle: dict,
) -> None:
    if item.kind.value == "discovered_document" and after.state in FINAL_STATES:
        try:  # the decision is already written, so a failed file move or manifest write never fails it
            apply_decision(settings, item.payload, after.effective["decision"])
        except Exception:  # noqa: BLE001
            logger.exception("Discovery decision not applied for %s/%s", run_id, item_key)
    if step == "second" and after.state == "second_done" and s.first.get("decision") == "correct":
        try:  # E56: the gold set grows; the decision is already written, so this never fails it
            record_confirmed_correction(
                bundle, s.first["corrected_value"], settings, citation=s.first.get("correction_citation"),
            )
        except Exception:  # noqa: BLE001
            logger.exception("Gold case not recorded for %s/%s", run_id, item_key)


def _decide_locked(
    run_store: RunStore, run_id: str, item_key: str, req: ItemDecisionRequest, principal: Principal, *,
    settings: Settings, content_store: DocumentContentStore | None, extra_reasons: tuple[str, ...] = (),
) -> dict:
    """One decision; the caller holds the run lock. `extra_reasons`: second-review reasons the caller adds."""
    item = get_item(run_store, run_id, item_key, principal)
    if item is None:
        raise DecisionError(404, "Review item not found")
    kind = item.kind.value
    barrier = kind == "barrier_cell"
    if barrier and needs_second_person(principal.user_id, item.payload["entered_by"], principal.approves_own):
        raise DecisionError(409, ENTERED_FACT)
    if kind == "other" and item.run_type != "extraction":
        raise DecisionError(400, "decide this item through its run's review endpoint")
    _check_kind(kind, req, principal)
    used = (item.payload.get("field") or {}).get("computed_used") if kind == "value" and req.decision == "approve" else None
    if used and changed_inputs(input_item_key(item.payload.get("issuer_key") or ""), used, effective_decisions(run_store, run_id)):
        raise DecisionError(409, INPUT_CHANGED)
    if kind == "conflict" and req.reason_code is None:  # the bare body (owner decision 2026-11-11)
        default = DecisionReason.CONFIRMED if req.decision == "approve" else DecisionReason.WRONG_VALUE
        req = req.model_copy(update={"reason_code": default})
    if req.reason_code is None or (req.context_etag is None and kind != "conflict"):
        raise DecisionError(422, "reason_code and context_etag are required")
    s = _state(run_store, run_id, item_key)
    if barrier and (why := _barrier_refused(run_store, item.payload, s.state, req.decision)):
        raise DecisionError(409, why)
    step = _step(s, req, principal, rating_change=barrier and item.payload["kind"] == "changed")
    bundle = build_context(run_store, run_id, item_key, principal, settings=settings, content_store=content_store)
    if req.context_etag is not None and bundle["etag"] != req.context_etag:
        raise DecisionError(409, CHANGED)
    field = bundle["field_definition"] or {}
    current = (bundle["value"] or {}).get("value")
    citation = _ground_correction_if_needed(
        req, bundle, field, current, content_store=content_store, fuzzy_threshold=settings.grounding_fuzzy_threshold,
    )
    reasons = _second_reasons_for_decision(
        run_store, run_id, item_key, item, req, s, step, field, current,
        sample_rate=settings.second_review_sample_rate, extra_reasons=extra_reasons,
    )
    second_required = bool(reasons) and not principal.approves_own  # the reasons stay on the row either way
    corrected = _normalise_corrected(kind, req)
    snapshot_id = write_snapshot(run_store, run_id, bundle)
    append_decision(run_store, run_id, ReviewDecision(
        item_key=item_key, decision=req.decision, reason_code=req.reason_code, reviewer=principal.name,
        user_id=principal.user_id, role=principal.role, corrected_value=corrected,
        correction_citation=citation, snapshot_id=snapshot_id, comment=req.comment, step=step,
        second_required=second_required, second_reasons=reasons,
    ))
    after = _state(run_store, run_id, item_key)
    _run_post_decision_hooks(settings, run_id, item_key, item, s, after, step, bundle)
    return {
        "state": after.state, "snapshot_id": snapshot_id, "second_reasons": reasons if second_required else [],
        "decided_at": after.rows[-1].get("decided_at") if after.rows else None,
    }


def _bulk_refusal(run_store: RunStore, run_id: str, it: BulkItem, principal: Principal, *,
                  settings: Settings, content_store: DocumentContentStore | None) -> str | None:
    item = get_item(run_store, run_id, it.item_key, principal)
    if item is None or item.kind.value != "value":
        return "is not a value item"
    if item.state != "pending" or item.escalated:
        return "is not pending" if item.state != "pending" else "is escalated"
    if item.high_risk:
        return "is high-risk"
    bundle = build_context(run_store, run_id, it.item_key, principal, settings=settings, content_store=content_store)
    if bundle["failed_checks"]:
        return "has a failing check"
    if bundle["etag"] != it.context_etag:
        return "changed since you loaded it; reload"
    return None


def _barrier_refusal(run_store: RunStore, run_id: str, it: BulkItem, principal: Principal, *,
                     settings: Settings, content_store: DocumentContentStore | None) -> str | None:
    item = get_item(run_store, run_id, it.item_key, principal)
    if item is None:
        return "was not found"
    if item.state in FINAL_STATES:
        return FINAL_ITEM
    if item.payload["kind"] == "changed":
        return "a rating change is not bulk-accepted"
    if item.payload["kind"] != "unchanged":
        return "no rating proposed"
    if needs_second_person(principal.user_id, item.payload["entered_by"], principal.approves_own):
        return ENTERED_FACT
    if item.state != "pending" or item.escalated:
        return "is not pending" if item.state != "pending" else "is escalated"
    if why := _barrier_refused(run_store, item.payload, item.state, "approve"):
        return why
    bundle = build_context(run_store, run_id, it.item_key, principal, settings=settings, content_store=content_store)
    return "changed since you loaded it; reload" if bundle["etag"] != it.context_etag else None


def _bulk_accept_barrier(
    run_store: RunStore, req: BulkAcceptRequest, principal: Principal, *,
    settings: Settings, content_store: DocumentContentStore | None,
) -> dict:
    """Approves what it can and lists the refused items with their reasons. The sample for a second
    reviewer is `bulk_accept_sample_rate` alone: at 0 no item goes to one."""
    approve = {"decision": "approve", "reason_code": "confirmed"}
    accepted, second, refused = 0, [], []
    for it in req.items:
        why = _barrier_refusal(run_store, req.run_id, it, principal, settings=settings, content_store=content_store)
        if why:
            refused.append({"item_key": it.item_key, "reason": why})
            continue
        out = _decide_locked(
            run_store, req.run_id, it.item_key, ItemDecisionRequest(**approve, context_etag=it.context_etag),
            principal, settings=settings, content_store=content_store,
            extra_reasons=("bulk_sample",) if sampled(it.item_key, settings.bulk_accept_sample_rate) else (),
        )
        accepted += 1
        if out["second_reasons"]:
            second.append(it.item_key)
    return {"accepted": accepted, "second_review": second, "refused": refused}


def bulk_accept(
    run_store: RunStore, req: BulkAcceptRequest, principal: Principal, *,
    settings: Settings, content_store: DocumentContentStore | None,
) -> dict:
    """Approves low-risk pending value items in one call (E61), or none: every item is checked
    before anything is written. The usual second-review rules apply, and a sample, never empty,
    is also sent to a second reviewer. An item's etag does not depend on other items' decisions."""
    keys = [it.item_key for it in req.items]
    if len(set(keys)) != len(keys):
        raise DecisionError(409, "an item is listed twice; nothing was accepted")
    manifest = run_store.load_manifest(req.run_id)
    with run_store.lock(req.run_id):
        if manifest is not None and manifest.run_type == BARRIER_RUN_TYPE:
            return _bulk_accept_barrier(run_store, req, principal, settings=settings, content_store=content_store)
        # ponytail: each item's context is built twice (check, then decide); share it if 200-item calls get slow
        for it in req.items:
            why = _bulk_refusal(run_store, req.run_id, it, principal, settings=settings, content_store=content_store)
            if why:
                raise DecisionError(409, f"{it.item_key} {why}; nothing was accepted")
        rate = settings.bulk_accept_sample_rate
        sample = {k for k in keys if sampled(k, rate)} or {min(keys, key=lambda k: sha256(k.encode()).hexdigest())}
        approve = {"decision": "approve", "reason_code": "confirmed"}
        second = []
        for it in req.items:
            out = _decide_locked(
                run_store, req.run_id, it.item_key, ItemDecisionRequest(**approve, context_etag=it.context_etag),
                principal, settings=settings, content_store=content_store,
                extra_reasons=("bulk_sample",) if it.item_key in sample else (),
            )
            if out["second_reasons"]:
                second.append(it.item_key)
    request_calculations(run_store, req.run_id, settings)  # once, after the lock
    return {"accepted": len(keys), "second_review": second}


NOT_REOPENED = {"barrier_cell", "quarantined_document", "discovered_document", "no_documents"}  # their final decision was used at once
NOT_YOURS = "Only the person who decided this can open it again"


def can_reopen(kind: str, state: str) -> bool:
    return not (kind in NOT_REOPENED and state in FINAL_STATES)


def reopen(run_store: RunStore, run_id: str, item_key: str, principal: Principal, *, settings: Settings, at: str | None = None) -> None:
    """Take back the item's last live decision, which only the person who made it may do. Appends a row; none is changed.
    `at`: the time of the decision meant, so that a second click does not take back the one before it.
    DecisionError 409 without a message of its own when the decision was used further (the caller names the workspace)."""
    with run_store.lock(run_id):
        item = get_item(run_store, run_id, item_key, principal)
        if item is None:
            raise DecisionError(404, "Review item not found")
        if at is not None and at != item.decided_at:
            raise DecisionError(409, CHANGED)
        if not item.reviewers or item.reviewers[-1] != principal.user_id:
            raise DecisionError(403, NOT_YOURS)
        if not can_reopen(item.kind.value, item.state):
            raise DecisionError(409, "")
        run_store.append_decision_row(run_id, {
            "item_key": item_key, "decision": "escalate", "step": REOPEN, "reviewer": principal.name,
            "user_id": principal.user_id, "role": principal.role, "decided_at": now_iso(),
        })
        if item.state == "second_done":
            drop_confirmed_correction(run_id, item_key, settings)
    request_calculations(run_store, run_id, settings)
