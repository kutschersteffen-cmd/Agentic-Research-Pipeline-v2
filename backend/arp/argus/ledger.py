"""What a person accepted of an extraction run: its final decisions and the value they leave (`accepted_field`)."""

from __future__ import annotations

from typing import NamedTuple

from arp.checks.numeric import parse_number
from arp.db.runs import RunStore
from arp.job_runtime.review_queue import effective_decisions, latest_decisions
from arp.schemas.review import results_field_key


class ReviewState(NamedTuple):
    """What `accepted_field` needs of a run: its final decisions by item key, the queued item keys, the decided item keys."""

    decided: dict[str, dict]
    queued: set[str]
    decided_keys: set[str]


def review_state(run_store: RunStore, run_id: str) -> ReviewState:
    return ReviewState(
        effective_decisions(run_store, run_id),
        {r["item_key"] for r in run_store.read_review_queue(run_id) if r.get("item_key")},
        set(latest_decisions(run_store, run_id)),
    )


def accepted_field(record: dict, f: dict, decided: dict[str, dict], queued: set[str], decided_keys: set[str]) -> dict | None:
    """The field as a person accepted it (an edit or correction merged over it), or None while nobody has accepted it."""
    key = results_field_key(record, f)
    if f.get("route") not in ("review", "hold") and key not in queued and key not in decided_keys:
        return f  # never needed review
    d = decided.get(key)
    if not d or d.get("decision") not in ("approve", "edit", "correct"):
        return None
    if d["decision"] == "approve":
        return f
    edit = d.get("corrected_value") or d.get("edited_value") or {}
    merged = {**f, **{k: v for k, v in edit.items() if k in ("value", "unit", "period_end")}}
    if "value" in edit:  # the old conversion belonged to the replaced value
        merged["canonical_value"] = merged["canonical_unit"] = None
        if isinstance(edit["value"], str) and (f.get("value") is None or _is_number(f["value"])) and (n := parse_number(edit["value"])) is not None:
            merged["value"] = int(n) if n.is_integer() else n  # the review form sends numbers as text
    return merged


def _is_number(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)
