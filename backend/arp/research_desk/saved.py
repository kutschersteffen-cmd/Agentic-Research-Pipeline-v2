"""Saved company data sources for Research Desk (spec research-desk-wave1, slice 3):
approved/edited/corrected review items and annual XBRL facts, ranked against the question."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select

from arp.config import get_settings
from arp.db import models as m
from arp.db.session import transaction
from arp.retrieval.select_evidence import select_relevant_chunks
from arp.schemas.common import DocType, DocumentChunk
from arp.storage.xbrl_models import FactRow
from arp.storage.xbrl_store import XbrlStore

MAX_SAVED_ROWS = 20
_APPROVED_DECISIONS = (m.DecisionKind.APPROVE, m.DecisionKind.EDIT, m.DecisionKind.CORRECT)
_ANNUAL_FORMS = frozenset({"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A", "ESEF"})


def is_annual(row: FactRow) -> bool:
    """True when the XBRL fact belongs to an annual filing (FY, instant or 350-380 day duration)."""
    if row.form not in _ANNUAL_FORMS or row.fiscal_period != "FY":
        return False
    if not row.period_start:
        return True
    try:
        days = (date.fromisoformat(row.period_end) - date.fromisoformat(row.period_start)).days
    except ValueError:
        return False
    return 350 <= days <= 380


def _clean_value(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def format_value(value: Any) -> str:
    """Format a saved numeric or string value without trailing `.0` for whole numbers."""
    if isinstance(value, bool):
        return str(value)
    return str(_clean_value(value))


def _latest_approved_review_rows(keys: list[str] | None = None) -> list[tuple]:
    """Latest decision per review item (selected BEFORE filtering by decision kind, so a later
    reject/escalate/hold excludes the item), kept only when that latest decision is approve/edit/correct."""
    latest = (
        select(
            m.ReviewDecision.review_item_id,
            m.ReviewDecision.decision,
            m.ReviewDecision.edited_value,
            m.ReviewDecision.row,
        )
        .where(m.ReviewDecision.review_item_id.is_not(None))
        .distinct(m.ReviewDecision.review_item_id)
        .order_by(m.ReviewDecision.review_item_id, m.ReviewDecision.id.desc())
        .subquery()
    )
    q = (
        select(
            m.ReviewItem.run_id,
            m.ReviewItem.item_key,
            m.ReviewItem.payload,
            latest.c.decision,
            latest.c.edited_value,
            latest.c.row,
        )
        .join(latest, m.ReviewItem.id == latest.c.review_item_id)
        .where(latest.c.decision.in_(_APPROVED_DECISIONS))
        .order_by(m.ReviewItem.id)
    )
    if keys is not None:
        q = q.where(m.ReviewItem.payload["company_id"].astext.in_(keys))
    with transaction() as s:
        return list(s.execute(q).all())


def _extract_review_value(
    decision_str: str,
    field: dict[str, Any],
    edited_value: Any,
    decision_row: dict[str, Any] | None,
) -> tuple[Any, str | None]:
    base_unit = field.get("unit")
    if decision_str == "approve":
        return field.get("value"), base_unit
    raw = edited_value
    if raw is None and isinstance(decision_row, dict):
        raw = decision_row.get("corrected_value")
        if raw is None:
            raw = decision_row.get("edited_value")
    if isinstance(raw, dict) and "value" in raw:
        unit = raw.get("unit") if raw.get("unit") is not None else base_unit
        return raw["value"], unit
    return raw, base_unit


def _parse_review_row(
    run_id: str,
    item_key: str,
    payload: Any,
    decision: Any,
    edited_value: Any,
    decision_row: Any,
    names: dict[str, str],
) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    company_id = payload.get("company_id")
    field = payload.get("field") if isinstance(payload.get("field"), dict) else {}
    field_id = payload.get("field_id") or field.get("field_id")
    period_end = payload.get("period_end") or field.get("period_end")
    if not company_id or not field_id:
        return None
    decision_str = decision.value if hasattr(decision, "value") else str(decision)
    value, unit = _extract_review_value(decision_str, field, edited_value, decision_row)
    if value is None:
        return None
    clean_val = _clean_value(value)
    company_name = names.get(str(company_id).upper(), str(company_id))
    val_part = " ".join(p for p in (format_value(clean_val), str(unit).strip() if unit else "") if p)
    text = " · ".join(
        p for p in (company_name, str(field_id), str(period_end) if period_end else "", val_part, f"reviewed value, run {run_id}") if p
    )
    return {
        "kind": "review_value",
        "company_id": str(company_id),
        "company_name": company_name,
        "run_id": run_id,
        "item_key": item_key,
        "field_id": str(field_id),
        "period_end": period_end,
        "value": clean_val,
        "unit": unit,
        "decision": decision_str,
        "text": text,
        "used": False,
    }


def load_review_values(
    keys: list[str],
    *,
    run_filters: dict[str, set[str] | None],
    names: dict[str, str],
) -> list[dict[str, Any]]:
    """Approved, edited, or corrected review items for the given company keys, honoring run scope filters."""
    if not keys:
        return []
    out: list[dict[str, Any]] = []
    for run_id, item_key, payload, decision, edited_value, decision_row in _latest_approved_review_rows(keys):
        cid = payload.get("company_id") if isinstance(payload, dict) else None
        allowed = run_filters.get(cid) if cid is not None else None
        if allowed is not None and run_id not in allowed:
            continue
        parsed = _parse_review_row(run_id, item_key, payload, decision, edited_value, decision_row, names)
        if parsed is not None:
            out.append(parsed)
    return out


def _xbrl_fact_source(cid: str, cik: str, row: FactRow, label: str | None, names: dict[str, str]) -> dict[str, Any]:
    clean_val = _clean_value(row.value)
    name_part = label or row.concept
    fy_part = " ".join(
        p for p in (f"FY{row.fiscal_year}" if row.fiscal_year is not None else "", row.fiscal_period or "") if p
    )
    val_part = " ".join(p for p in (format_value(clean_val), (row.unit or "").strip()) if p)
    filing_part = " ".join(p for p in (row.form or "", f"filed {row.filed}" if row.filed else "") if p)
    tail = f"XBRL fact, {filing_part}" if filing_part else "XBRL fact"
    text = " · ".join(p for p in (name_part, fy_part, val_part, tail) if p)
    return {
        "kind": "xbrl_fact",
        "company_id": cid,
        "company_name": names.get(cid.upper(), cid),
        "cik": cik,
        "concept": row.concept,
        "label": label,
        "fiscal_year": row.fiscal_year,
        "fiscal_period": row.fiscal_period,
        "period_end": row.period_end,
        "value": clean_val,
        "unit": row.unit,
        "form": row.form,
        "filed": row.filed,
        "text": text,
        "used": False,
    }


def load_xbrl_facts(
    keys: list[str],
    *,
    names: dict[str, str],
    store: XbrlStore | None = None,
) -> list[dict[str, Any]]:
    """Annual XBRL facts for every CIK fetched by any company key in `keys`."""
    if not keys:
        return []
    wanted = set(keys)
    xbrl = store or XbrlStore(get_settings().xbrl_dir)
    out: list[dict[str, Any]] = []
    for cik in xbrl.ciks():
        matched = [cid for cid in xbrl.company_ids(cik) if cid in wanted]
        if not matched:
            continue
        labels = {f"{c.taxonomy}:{c.concept}": c.label for c in xbrl.read_catalog(cik)}
        annual = [row for row in xbrl.read_facts(cik) if is_annual(row)]
        for cid in matched:
            for row in annual:
                out.append(_xbrl_fact_source(cid, cik, row, labels.get(row.tag_id), names))
    return out


def rank_saved_rows(
    rows: list[dict[str, Any]],
    question: str,
    *,
    max_rows: int = MAX_SAVED_ROWS,
) -> list[dict[str, Any]]:
    """Rank saved rows against the question via `select_relevant_chunks`, keeping at most `max_rows` hits."""
    if not rows or not question.strip():
        return []
    by_id: dict[str, dict[str, Any]] = {}
    chunks: list[DocumentChunk] = []
    for idx, row in enumerate(rows):
        chunk_id = f"saved:{idx}"
        by_id[chunk_id] = row
        chunks.append(
            DocumentChunk(
                chunk_id=chunk_id,
                doc_id=f"saved:{row['kind']}:{row['company_id']}",
                company_id=row["company_id"],
                doc_type=DocType.OTHER,
                text=row["text"],
                char_start=0,
                char_end=len(row["text"]),
            )
        )
    picked = select_relevant_chunks(
        chunks,
        question.split(),
        max_chunks=max_rows,
        require_hit=True,
        fallback_to_all=False,
    )
    return [by_id[c.chunk_id] for c in picked]


def pick_saved_sources(
    keys: list[str],
    *,
    run_filters: dict[str, set[str] | None],
    question: str,
    names: dict[str, str],
) -> list[dict[str, Any]]:
    """Load and rank all saved company data (reviewed values + annual XBRL facts) for a turn."""
    combined = load_review_values(keys, run_filters=run_filters, names=names) + load_xbrl_facts(keys, names=names)
    return rank_saved_rows(combined, question)


def company_saved_summaries(*, store: XbrlStore | None = None) -> tuple[dict[str, int], dict[str, tuple[int, int]]]:
    """Per-company counts of approved/edited/corrected review values and min/max annual XBRL fiscal years."""
    reviewed_counts: dict[str, int] = {}
    for run_id, item_key, payload, decision, edited_value, decision_row in _latest_approved_review_rows(None):
        parsed = _parse_review_row(run_id, item_key, payload, decision, edited_value, decision_row, {})
        if parsed is not None:
            cid = parsed["company_id"]
            reviewed_counts[cid] = reviewed_counts.get(cid, 0) + 1

    xbrl = store or XbrlStore(get_settings().xbrl_dir)
    xbrl_years: dict[str, tuple[int, int]] = {}
    for cik in xbrl.ciks():
        years = [row.fiscal_year for row in xbrl.read_facts(cik) if is_annual(row) and row.fiscal_year is not None]
        if not years:
            continue
        lo, hi = min(years), max(years)
        for cid in xbrl.company_ids(cik):
            prev = xbrl_years.get(cid)
            xbrl_years[cid] = (lo, hi) if prev is None else (min(prev[0], lo), max(prev[1], hi))
    return reviewed_counts, xbrl_years
