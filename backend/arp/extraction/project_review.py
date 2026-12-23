"""A project's own review rules, applied after routing (spec argus-projects). Plain values only: no project types are
imported here, so the extraction package stays independent of `arp.domains.argus.projects`."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from arp.schemas.datapoints import ExtractedField, RouteKind

NOT_APPLICABLE = "not_applicable_by_rule"
ALWAYS_REVIEW = "project_always_review"
SAMPLE = "project_sample"
FIELD_NOT_READY = "field_not_ready"


def _sampled(sample_pct: float, run_id: str, company_id: str, field_id: str) -> bool:
    """A fixed share of values: the same run, company and field always give the same answer."""
    digest = hashlib.sha256(f"{run_id}:{company_id}:{field_id}".encode()).hexdigest()
    return int(digest[:8], 16) % 10000 < sample_pct * 100


def apply_project_review(
    route: str, reason: str | None, *, review: Mapping[str, Any] | Any, run_id: str, company_id: str, field_id: str, found: bool = True
) -> tuple[str, str | None]:
    """The route and reason after the project's review rules. Only an `auto_accept` value can change, and not one that
    is auto-accepted as not applicable by rule. `review` is `{"sample_pct": float, "always_review_fields": [field_id],
    "not_ready_fields": [field_id]}` (the last one only on a run started with `require_ready`) or an object with those
    attributes; a value (`found`) of a not-ready field goes to review first, then always-review, then the sample."""
    if route != RouteKind.AUTO_ACCEPT or reason == NOT_APPLICABLE:
        return route, reason
    get = review.get if isinstance(review, Mapping) else lambda k, d=None: getattr(review, k, d)
    if found and field_id in (get("not_ready_fields") or []):
        return RouteKind.REVIEW.value, FIELD_NOT_READY
    if field_id in (get("always_review_fields") or []):
        return RouteKind.REVIEW.value, ALWAYS_REVIEW
    if _sampled(float(get("sample_pct") or 0), run_id, company_id, field_id):
        return RouteKind.REVIEW.value, SAMPLE
    return route, reason


def apply_project_review_rows(
    rows: list[ExtractedField], review: Mapping[str, Any] | None, *, run_id: str, company_id: str
) -> list[ExtractedField]:
    """`rows` with the review rules applied; without rules (a standard run) the rows are returned as they are."""
    if not review:
        return rows
    out = []
    for f in rows:
        reason = f.route_reasons[0] if f.route_reasons else None
        kind, new_reason = apply_project_review(
            f.route or "", reason, review=review, run_id=run_id, company_id=company_id, field_id=f.field_id,
            found=f.value is not None)
        changed = new_reason != reason
        out.append(f.model_copy(update={"route": RouteKind(kind), "route_reasons": [new_reason]}) if changed else f)
    return out
