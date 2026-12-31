from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from arp.core.amounts import currency_of, needs_country
from arp.core.review_state import LEGACY_COSIGN, cosign_rule  # noqa: F401
from arp.db.companies import countries_of
from arp.db.runs import ReviewRows, RunStore
from arp.db.session import transaction
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.review_queue import (
    FINAL_STATES,
    ItemState,
    blind_for,
    item_states,
    public_decision,
    states_of_run,
    states_of_runs,
)
from arp.schemas.common import RunManifest
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.review import ReviewItem, ReviewItemKind, field_item_key, held_item_key, period_key
from arp.schemas.transition_barrier import BARRIER_RUN_TYPE

if TYPE_CHECKING:
    from arp.core.auth import Principal

REVIEWABLE_RUN_TYPES = ("theme", "extraction", "identity", "transition_plan", "holdings", "discovery", BARRIER_RUN_TYPE)  # never voting


def _queue_kind(run_type: str, row: dict) -> ReviewItemKind:
    if row.get("kind") == "conflict" and "accepted" in row:  # a fact conflict; barrier rows use kind "conflict" too
        return ReviewItemKind.CONFLICT
    if run_type == "extraction":
        return ReviewItemKind.VALUE if "field" in row or "fields" in row else ReviewItemKind.OTHER  # else a PreStepFailed report
    if run_type == "identity":
        return ReviewItemKind.IDENTITY
    if run_type == "holdings":
        return ReviewItemKind.SECURITY
    if run_type == BARRIER_RUN_TYPE:
        return ReviewItemKind.BARRIER_CELL
    if run_type == "discovery":
        return ReviewItemKind.DISCOVERED_DOCUMENT if "url" in row else ReviewItemKind.NO_DOCUMENTS
    if run_type == "theme" and row.get("kind") == "sector_code":
        return ReviewItemKind.SECTOR_CODE
    return ReviewItemKind.OTHER


def run_items(
    run_store: RunStore, manifest: RunManifest, principal: Principal, *, unqueued: tuple = (),
) -> list[ReviewItem]:
    """Every review item of one run, in any state. `unqueued`: (key, kind, payload) rows after the queue's."""
    run_id = manifest.run_id
    extraction = manifest.run_type == "extraction"
    states = item_states(run_store, run_id)
    if not run_store.is_locked_here(run_id):
        rows = run_store.read_review_rows([run_id], results_for=frozenset([run_id] if extraction else []))[run_id]
        return _items(run_store, manifest, principal, rows.queue, rows.results, rows.restatements, states, _schema(rows), unqueued)
    return _items(  # inside `lock`, with what this thread has written and not yet committed
        run_store, manifest, principal, run_store.read_review_queue(run_id),
        run_store.read_results(run_id) if extraction else [], run_store.read_restatements(run_id) if extraction else [],
        states, load_run_schema(run_store, run_id), unqueued,
    )


def _schema(rows: ReviewRows) -> DataPointSchema | None:
    return DataPointSchema.model_validate(rows.schemas[0]) if rows.schemas else None


def _items(
    run_store: RunStore, manifest: RunManifest, principal: Principal, queue_rows: list[dict], results: list[dict],
    restatements: list[dict], states: dict[str, ItemState], schema: DataPointSchema | None, unqueued: tuple = (),
) -> list[ReviewItem]:
    run_id, run_type = manifest.run_id, manifest.run_type
    queue = {q["item_key"]: q for q in queue_rows}  # re-queued: last row wins
    rows = [(k, _queue_kind(run_type, q), q) for k, q in queue.items()]
    if run_type == "extraction":
        for r in results:
            extra = {"company_id": r.get("company_id"), "name": r.get("name"), "issuer_key": r.get("issuer_key")}
            rows += [(held_item_key(r.get("company_id"), d["doc_id"]), ReviewItemKind.QUARANTINED_DOCUMENT, {**d, **extra})
                     for d in r.get("held_documents", [])]
        rows += [(c["candidate_id"], ReviewItemKind.RESTATEMENT_CANDIDATE, c)
                 for c in restatements]
    rows += list(unqueued)
    risky = {f.field_id for f in schema.fields if f.high_risk} if schema else set()
    items = []
    for key, kind, payload in rows:
        s = states.get(key) or ItemState()
        if kind is ReviewItemKind.OTHER and s.rows and not (run_type == "extraction" and s.escalated):
            # legacy kinds: any decision is final (today's rule); an extraction failure report's escalate stays pending
            s = ItemState(state="final", effective=s.rows[-1], rows=s.rows)
        high_risk = kind in (ReviewItemKind.VALUE, ReviewItemKind.RESTATEMENT_CANDIDATE) and payload.get("field_id") in risky
        row = s.first if s.state == "first_done" else (s.effective or s.second)
        blind = row is None or blind_for(s, principal, high_risk=high_risk)
        items.append(ReviewItem(
            item_key=key, kind=kind, run_id=run_id, run_type=run_type, payload=payload, state=s.state,
            escalated=s.escalated, high_risk=high_risk, decision=None if blind else public_decision(row, principal),
            reviewers=[r.get("user_id") for r in s.rows], decided_at=s.rows[-1].get("decided_at") if s.rows else None,
        ))
    _name_currencies(run_store, items)
    return items


def _name_currencies(run_store: RunStore, items: list[ReviewItem]) -> None:
    """Sets `currency` on the values that are amounts: the one in the unit, else the one the extraction read, else USD for a bare `$` of a company
    in the United States and `$` for any other. The register is read once, and only for a bare `$` that nothing else explains."""
    asks: list[ReviewItem] = []
    for item in items:
        field = item.payload.get("field")
        if item.kind is not ReviewItemKind.VALUE or not isinstance(field, dict) or not field.get("unit"):
            continue
        item.currency = currency_of(field["unit"], field.get("canonical_unit"), None)
        if needs_country(field["unit"], field.get("canonical_unit")) and item.payload.get("company_id"):
            asks.append(item)
    if asks:
        with transaction(run_store.dsn) as session:
            countries = countries_of(session, {i.payload["company_id"] for i in asks}, {i.run_id for i in asks})
        for item in asks:
            field = item.payload["field"]
            item.currency = currency_of(field["unit"], field.get("canonical_unit"), countries.get(item.payload["company_id"]))


def list_open_items(
    run_store: RunStore, principal: Principal, *, run_id: str | None = None, slim: bool = False, project: str | None = None,
) -> list[ReviewItem]:
    """Open items of every reviewable run (or of `run_id`), reading all runs' rows in a fixed number of statements.
    `slim`: for lists and counts, each item's payload holds only what decides its kind, state and place, and its company name (see `read_review_rows`)."""
    manifests = [run_store.load_manifest(run_id)] if run_id else run_store.list_runs()
    manifests = [m for m in manifests if m is not None and m.run_type in REVIEWABLE_RUN_TYPES]
    if project is not None:  # a dry run of the workbench is not the project's work
        manifests = [m for m in manifests if m.params.get("project_id") == project and not m.params.get("workbench_id")]
    rows = run_store.read_review_rows(
        [m.run_id for m in manifests], results_for=frozenset(m.run_id for m in manifests if m.run_type == "extraction"), slim=slim,
    )
    states = states_of_runs(run_store, manifests)
    return [
        i for m in manifests
        for i in _items(
            run_store, m, principal, rows[m.run_id].queue, rows[m.run_id].results, rows[m.run_id].restatements,
            states[m.run_id], _schema(rows[m.run_id]),
        )
        if i.state not in FINAL_STATES
    ]


def open_item_summary(run_store: RunStore, principal: Principal) -> dict:
    """What the counts need of the open items, without their payloads: `by_kind` (item kind -> open items) and `value_runs` (the runs with
    an open value or conflict, which the Inbox shows as one row each). `values_waiting`: the open values the viewer has decided and a second
    person confirms, so nothing is left for the viewer to do there; none for who approves their own work. `by_run` (run -> open items) leaves
    such items out."""
    items = list_open_items(run_store, principal, slim=True)
    values = [i for i in items if i.kind in (ReviewItemKind.VALUE, ReviewItemKind.CONFLICT)]
    value_runs = {i.run_id for i in values}

    def is_waiting(i: ReviewItem) -> bool:
        return not principal.approves_own and i.state == "first_done" and i.decision is not None and bool(i.decision.get("mine"))

    by_kind = Counter(i.kind.value for i in items)
    return {"total": len(items), "by_kind": dict(by_kind), "by_run": dict(Counter(i.run_id for i in items if not is_waiting(i))),
            "value_runs": sorted(value_runs), "values_waiting": sum(is_waiting(i) for i in values)}


def get_item(run_store: RunStore, run_id: str, item_key: str, principal: Principal) -> ReviewItem | None:
    m = run_store.load_manifest(run_id)
    if m is None or m.run_type not in REVIEWABLE_RUN_TYPES:
        return None
    if queued := run_store.read_queued_item(run_id, item_key):  # most items: read this row alone, not the whole run
        return _items(run_store, m, principal, [queued], [], [], states_of_run(run_store, run_id), load_run_schema(run_store, run_id))[0]
    unqueued = _field_row(run_store, run_id, item_key) if m.run_type == "extraction" else ()
    return next((i for i in run_items(run_store, m, principal, unqueued=unqueued) if i.item_key == item_key), None)


def _field_row(run_store: RunStore, run_id: str, item_key: str) -> tuple:
    """A non-held results field outside the queue (auto-accepted, legacy unflagged, or a run queued per company):
    decidable as a value item, but never listed as open. A queued row with the same key comes first."""
    for r in run_store.read_results(run_id):
        issuer = r.get("issuer_key", "")
        for f in r.get("fields", []):
            if f.get("route") != "hold" and field_item_key(issuer, f["field_id"], period_key(f)) == item_key:  # held: approver release only
                return ((item_key, ReviewItemKind.VALUE, {
                    "item_key": item_key, "issuer_key": issuer, "company_id": r.get("company_id"), "name": r.get("name"),
                    "field_id": f["field_id"], "period_end": f.get("period_end"), "field": f,
                }),)
    return ()
