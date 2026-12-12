"""Promote ratified human review overrides into versioned tune/holdout golden-set JSON files.

Enforces three invariants for the Self-Improvement Cycle (Phase 1):
1. Only final (`FINAL_STATES`) reviewer decisions are promoted; pending or escalated items are ignored.
2. Cases are deduplicated by `(company_id, field_id, period_end)`.
3. An existing case's `split` (`tune` or `holdout`) is immutable on re-promotion so unseen holdout cases
   never leak into the tuning split.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from arp.core.atomic_io import atomic_write_text
from arp.golden_set.export import final_decisions
from arp.schemas.datapoints import DataPointSchema, FieldDataType, ValueState
from arp.schemas.review import DecisionKind, DecisionReason, ReviewDecision, field_item_key, period_key
from arp.storage.run_store import RunStore

SplitName = Literal["tune", "holdout"]

_BOOLEANS = {"true": True, "yes": True, "false": False, "no": False}
_NUMERIC_TYPES = {FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE}


class PromotedCitation(BaseModel):
    doc_id: str = ""
    page: int | None = None
    span_text: str = ""


class PromotedOverrideCase(BaseModel):
    case_key: str
    company_id: str
    company_name: str = ""
    field_id: str
    period_end: str | None = None
    expected_value: Any = None
    value_state: ValueState = ValueState.FOUND
    decision: str
    reason_code: str = ""
    split: SplitName
    source_run_id: str
    citation: PromotedCitation | None = None
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class PromotedGoldenDataset(BaseModel):
    schema_version: int = 1
    holdout_ratio: float = 0.30
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    cases: list[PromotedOverrideCase] = Field(default_factory=list)


class PromoteSummary(BaseModel):
    run_id: str
    out_path: str
    added: int
    updated: int
    skipped_non_override: int
    total_cases: int
    tune_cases: int
    holdout_cases: int


def deterministic_split(
    company_id: str,
    field_id: str,
    period_end: str | None,
    *,
    holdout_ratio: float = 0.30,
) -> SplitName:
    """Assign a stable `tune` or `holdout` split from the canonical case key."""
    if holdout_ratio <= 0.0:
        return "tune"
    if holdout_ratio >= 1.0:
        return "holdout"
    key = f"{company_id}|{field_id}|{period_end or ''}"
    bucket = int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) / 0x100000000
    return "holdout" if bucket < holdout_ratio else "tune"


def _value_state(value: Any) -> ValueState:
    if value is None:
        return ValueState.NOT_FOUND
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
        return ValueState.ZERO
    return ValueState.FOUND


def _parse_numeric(cleaned: str) -> float | None:
    token = cleaned.replace(",", "").replace(" ", "").rstrip("%")
    try:
        return float(token)
    except ValueError:
        return None


def _coerce_value(value: Any, data_type: FieldDataType | None) -> Any:
    if not isinstance(value, str):
        return value
    cleaned = value.strip()
    if not cleaned:
        return None
    if data_type == FieldDataType.BOOLEAN:
        return _BOOLEANS.get(cleaned.lower(), cleaned)
    if data_type in _NUMERIC_TYPES:
        parsed = _parse_numeric(cleaned)
        return cleaned if parsed is None else parsed
    return cleaned


def _extract_citation(decision_row: dict[str, Any], field_row: dict[str, Any]) -> PromotedCitation | None:
    cit = decision_row.get("correction_citation")
    if isinstance(cit, dict) and (cit.get("doc_id") or cit.get("span_text") or cit.get("quote")):
        return PromotedCitation(
            doc_id=str(cit.get("doc_id") or ""),
            page=cit.get("page") if isinstance(cit.get("page"), int) else None,
            span_text=str(cit.get("span_text") or cit.get("quote") or "")[:400],
        )
    citations = field_row.get("citations") or []
    if isinstance(citations, list) and citations and isinstance(citations[0], dict):
        first = citations[0]
        return PromotedCitation(
            doc_id=str(first.get("doc_id") or ""),
            page=first.get("page") if isinstance(first.get("page"), int) else None,
            span_text=str(first.get("span_text") or first.get("quote") or "")[:400],
        )
    return None


def _build_case(
    *,
    run_id: str,
    company_id: str,
    company_name: str,
    field_row: dict[str, Any],
    decision_row: dict[str, Any],
    data_type: FieldDataType | None,
    include_approved: bool,
    holdout_ratio: float,
    existing_split: SplitName | None,
) -> PromotedOverrideCase | None:
    kind = decision_row.get("decision")
    reason = str(decision_row.get("reason_code") or "")
    period = field_row.get("period_end")

    if kind == DecisionKind.CORRECT and decision_row.get("corrected_value") is not None:
        corrected = decision_row["corrected_value"]
        val = _coerce_value(corrected.get("value"), data_type)
        state = _value_state(val)
        period = corrected.get("period_end") or period
    elif kind == DecisionKind.REJECT and reason == DecisionReason.NOT_DISCLOSED:
        val, state = None, ValueState.NOT_FOUND
    elif include_approved and kind == DecisionKind.APPROVE:
        val = (
            field_row["canonical_value"]
            if field_row.get("canonical_value") is not None
            else field_row.get("value")
        )
        state = ValueState(field_row["value_state"]) if "value_state" in field_row else _value_state(val)
    else:
        return None

    field_id = str(field_row["field_id"])
    case_key = f"{company_id}|{field_id}|{period or ''}"
    split = existing_split or deterministic_split(company_id, field_id, period, holdout_ratio=holdout_ratio)
    return PromotedOverrideCase(
        case_key=case_key,
        company_id=company_id,
        company_name=company_name,
        field_id=field_id,
        period_end=period,
        expected_value=val,
        value_state=state,
        decision=str(kind),
        reason_code=reason,
        split=split,
        source_run_id=run_id,
        citation=_extract_citation(decision_row, field_row),
    )


def promote_overrides(
    run_store: RunStore,
    run_id: str,
    decisions: list[ReviewDecision],
    *,
    out_path: Path,
    schema: DataPointSchema | None = None,
    holdout_ratio: float = 0.30,
    include_approved: bool = False,
) -> PromoteSummary:
    """Promote final review overrides from a run into `out_path` with immutable tune/holdout splits."""
    existing_ds = (
        PromotedGoldenDataset.model_validate_json(out_path.read_text(encoding="utf-8"))
        if out_path.is_file()
        else PromotedGoldenDataset(holdout_ratio=holdout_ratio)
    )
    by_key: dict[str, PromotedOverrideCase] = {c.case_key: c for c in existing_ds.cases}
    data_types = {f.field_id: f.data_type for f in schema.fields} if schema else {}
    refs = {c.company_id: c for c in run_store.load_companies(run_id) or []}
    final_map = final_decisions(decisions)

    added = 0
    updated = 0
    skipped = 0

    for row in run_store.read_results(run_id):
        issuer = row.get("issuer_key", "")
        company_id = str(row["company_id"])
        ref = refs.get(company_id)
        company_name = ref.name if ref is not None else str(row.get("name") or company_id)

        for field_row in row.get("fields", []):
            item_key = field_item_key(issuer, field_row["field_id"], period_key(field_row))
            dec = final_map.get(item_key)
            if dec is None:
                continue
            period_hint = (
                (dec.get("corrected_value") or {}).get("period_end")
                if dec.get("decision") == DecisionKind.CORRECT
                else None
            ) or field_row.get("period_end")
            prospective_key = f"{company_id}|{field_row['field_id']}|{period_hint or ''}"
            prev = by_key.get(prospective_key)
            case = _build_case(
                run_id=run_id,
                company_id=company_id,
                company_name=company_name,
                field_row=field_row,
                decision_row=dec,
                data_type=data_types.get(field_row["field_id"]),
                include_approved=include_approved,
                holdout_ratio=holdout_ratio,
                existing_split=prev.split if prev is not None else None,
            )
            if case is None:
                skipped += 1
                continue
            if case.case_key in by_key:
                updated += 1
            else:
                added += 1
            by_key[case.case_key] = case

    sorted_cases = sorted(by_key.values(), key=lambda c: c.case_key)
    updated_ds = PromotedGoldenDataset(
        schema_version=existing_ds.schema_version,
        holdout_ratio=holdout_ratio,
        updated_at=datetime.now(UTC).isoformat(),
        cases=sorted_cases,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out_path, json.dumps(updated_ds.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n")

    tune_count = sum(1 for c in sorted_cases if c.split == "tune")
    holdout_count = sum(1 for c in sorted_cases if c.split == "holdout")
    return PromoteSummary(
        run_id=run_id,
        out_path=str(out_path),
        added=added,
        updated=updated,
        skipped_non_override=skipped,
        total_cases=len(sorted_cases),
        tune_cases=tune_count,
        holdout_cases=holdout_count,
    )
