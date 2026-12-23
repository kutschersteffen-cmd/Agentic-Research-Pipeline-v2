"""The run-wide walkthrough: what a whole extraction run cost in time, tokens and money, and where each value spent it.

Read from what the run stored: the manifest, the results rows, each company's trace (seconds per graph node, per
value) and the step tally (seconds per node, per company). Nothing is recomputed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from arp.argus.ledger import ReviewState, accepted_field, review_state
from arp.argus.progress import STAGES
from arp.job_runtime.step_tally import step_counts
from arp.job_runtime.trace import read_trace
from arp.schemas.review import results_field_key

_STEP_NAMES = {name: nodes for name, nodes in STAGES}
_COST_STEPS = ("extractor", "gate", "verifier", "adjudicator", "vision")  # the trace entries that carry a `cost_usd`
MAX_CELLS = 2000  # what the page gets at most; `matching` says how many fit the filters


@dataclass(frozen=True, slots=True)
class CellFilter:
    """The walkthrough's filter bar; every part that is set must hold (AND)."""

    company: str | None = None
    field: str | None = None
    status: str | None = None
    min_cost: float | None = None

    def keeps(self, cell: dict) -> bool:
        return (
            (self.company is None or cell["company_id"] == self.company)
            and (self.field is None or cell["field_id"] == self.field)
            and (self.status is None or cell["status"] == self.status)
            and (self.min_cost is None or (cell["cost_usd"] is not None and cell["cost_usd"] >= self.min_cost))
        )


def _seconds(started: str, ended: str) -> float:
    return max(0.0, (datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds())


def _status(record: dict, f: dict, review: ReviewState) -> str:
    """`rejected`, `not_found`, `accepted` or `needs_you`, first match wins (walkthrough-pages spec, item 8)."""
    if review.decided.get(results_field_key(record, f), {}).get("decision") == "reject":
        return "rejected"
    accepted = accepted_field(record, f, *review)
    if (accepted or f).get("value") is None:  # a person's edit or correction may have given it one
        return "not_found"
    return "accepted" if accepted else "needs_you"


def _cost(entry: dict) -> float | None:
    """The field's trace cost over every step that reports one; None when no step does."""
    costs = [c for step in _COST_STEPS if (c := (entry.get(step) or {}).get("cost_usd")) is not None]
    return round(sum(costs), 6) if costs else None


def run_walkthrough(run_store, run_id: str, cell_filter: CellFilter = CellFilter()) -> dict | None:
    """None when there is no such extraction run. The tiles and `reads` cover the whole run; `cells` only what passes the filter."""
    m = run_store.load_manifest(run_id)
    if m is None or m.run_type != "extraction":
        return None
    review = review_state(run_store, run_id)
    cells, companies, fields, disagreed, reads = [], [], {}, 0, {}
    for rec in run_store.read_results(run_id):
        company_id = rec.get("company_id")
        companies.append({"company_id": company_id, "company": rec.get("name")})
        trace = (read_trace(run_store, run_id, company_id) or {}).get("fields", {}) if company_id else {}
        tally = step_counts(run_store, run_id, company_id)[0].get("seconds") or {}
        reads[company_id] = round(sum(tally.get(n, 0) for n in _STEP_NAMES["read"]), 2) if tally else None
        for f in rec.get("fields") or []:
            if "verifier_disagrees" in [str(r) for r in f.get("review_reasons") or []]:
                disagreed += 1
            entry = trace.get(f.get("field_id")) or {}
            seconds = entry.get("seconds") or {}
            fields.setdefault(f.get("field_id"), f.get("field_name") or f.get("field_id"))
            cells.append({
                "field": f.get("field_name") or f.get("field_id"), "field_id": f.get("field_id"), "company_id": company_id,
                "company": rec.get("name"), "period_end": f.get("period_end"), "seconds": round(sum(seconds.values()), 2),
                "steps": {name: round(sum(seconds.get(n, 0) for n in nodes), 2) for name, nodes in STAGES if name != "read"},
                "status": _status(rec, f, review), "cost_usd": _cost(entry), "grouped": bool(entry.get("grouped")),
            })
    shown = [c for c in cells if cell_filter.keeps(c)]
    return {
        "run_id": run_id, "values": len(cells), "seconds": round(_seconds(m.created_at, m.updated_at)),
        "tokens": m.input_tokens + m.output_tokens, "cost_usd": m.estimated_cost_usd, "disagreed": disagreed,
        "cells": shown[:MAX_CELLS], "reads": reads, "matching": len(shown), "truncated": len(shown) > MAX_CELLS,
        "companies": companies, "fields": [{"field_id": k, "field": v} for k, v in fields.items()],
    }
