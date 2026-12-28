"""How right a project's run is: its rows against the values people checked (`yardstick.py` does the comparing).

Checked values come from two places: a list a person saved for the project, and the final decisions of its review queue.
A value marked `held_out` is set aside for the final check (`final_check.py`): nothing here counts it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.argus.projects import store
from arp.domains.argus.projects.store import Conflict, Invalid
from arp.domains.argus.projects.yardstick import CheckedFact, Comparison, Finding, Tally, answers_of, compare
from arp.extraction.project_review import NOT_APPLICABLE, apply_project_review
from arp.job_runtime.review_queue import effective_decisions
from arp.normalise.units import convert
from arp.retrieval.content_store_factory import content_store_for
from arp.review.context import page_window
from arp.schemas.common import JobStatus
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, RouteKind
from arp.schemas.review import results_field_key

NAMESPACE = "argus_checked_values"
MAX_VALUES = 5000
ENDED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


class CheckedValues(BaseModel):
    """`PUT /api/argus/projects/{id}/checked-values`: replaces the whole list."""

    model_config = ConfigDict(extra="forbid")

    values: list[CheckedFact] = Field(max_length=MAX_VALUES)


class Measured(BaseModel):
    """What one run got right of the checked values learned from. Those set aside for the final check are not in it."""

    run_id: str
    companies: int = Field(description="Companies of the run that have a checked value learned from.")
    learning: Tally
    fields: dict[str, Tally] = Field(description="Field id -> its counts.")
    causes: dict[str, int] = Field(description="Cause -> how many errors of the learning values it explains.")
    cost_usd: float
    seconds: float
    reused_answers: bool = Field(default=False, description="Some model answers came from the disk cache, so cost and time are too low.")


# --- the checked values ----------------------------------------------------------------------------------------------


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(settings), NAMESPACE)


def saved_values(project_id: str, settings: Settings) -> CheckedValues:
    return CheckedValues.model_validate(_repo(settings).get(project_id) or {"values": []})


def save_values(project_id: str, body: CheckedValues, settings: Settings) -> CheckedValues:
    """Replaces the project's list. Every value names a field of the project's schema and has its own id, and a company is
    either learned from or held out."""
    project = store.get_project(project_id)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    known = {f.field_id for f in SchemaRegistry(require_dsn(settings)).get(project.schema_ref.schema_id, project.schema_ref.version).fields}
    if unknown := sorted({v.field_id for v in body.values} - known):
        raise Invalid(f"The project's schema has no field {', '.join(unknown)}.")
    if len({v.fact_id for v in body.values}) < len(body.values):
        raise Invalid("Two values have the same fact_id.")
    if both := {v.company_id for v in body.values if v.held_out} & {v.company_id for v in body.values if not v.held_out}:
        raise Invalid(f"Some values of {sorted(both)[0]} are held out and some are not. Hold out whole companies.")
    _repo(settings).put(project_id, body.model_dump(mode="json"))
    return body


def _decided(row: dict, decision: dict, field: FieldDefinition, company_id: str, key: str) -> CheckedFact | None:
    """The checked value a final review decision states; None where it states none (an open value, a corrected text unit)."""
    kind = decision.get("decision")
    value, unit = row.get("value"), row.get("unit")
    if kind in ("correct", "edit"):
        new = decision.get("corrected_value") or decision.get("edited_value") or {}
        value, unit = new.get("value"), new.get("unit") or unit
    elif kind == "approve" and row.get("canonical_value") is not None:
        value, unit = row["canonical_value"], row.get("canonical_unit")
    if value is None or kind not in ("approve", "correct", "edit", "reject"):
        return None
    if field.unit and isinstance(value, (int, float)) and not isinstance(value, bool):
        value = convert(float(value), unit or field.unit, field.unit).value
        unit = field.unit
        if value is None:
            return None
    end = row.get("period_end")
    return CheckedFact(fact_id=f"review:{key}", company_id=company_id, field_id=field.field_id, name=row.get("object_name") or "", value=value,
                       unit=unit if field.unit else None, year=int(end[:4]) if end else None, answers=answers_of(row) if kind == "approve" else {},
                       right=kind != "reject", checked_by=str(decision.get("user_id") or "review"))


def reviewed_values(run_id: str, schema: DataPointSchema, run_store: RunStore) -> list[CheckedFact]:
    """The final decisions of the run's review queue as checked values."""
    decisions = effective_decisions(run_store, run_id)
    ids, by_id = registry_ids(run_store, run_id), {f.field_id: f for f in schema.fields}
    out = {}
    for record in run_store.read_results(run_id) if decisions else []:
        for row in record.get("fields") or []:
            key = results_field_key(record, row)
            field = by_id.get(row.get("field_id"))
            company_id = ids.get(record["company_id"], record["company_id"])
            if field and key in decisions and (fact := _decided(row, decisions[key], field, company_id, key)):
                out[fact.fact_id] = fact
    return list(out.values())


# --- measuring -------------------------------------------------------------------------------------------------------


def registry_ids(run_store: RunStore, run_id: str) -> dict[str, str]:
    """A run's own company id -> the registry's, which checked values use."""
    return {c.company_id: str(c.entity_id) for c in run_store.load_companies(run_id) or [] if c.entity_id}


def _with_review_rules(record: dict, review: dict | None, run_id: str) -> dict:
    """The record with the run's own review rules on every row. The run asked them only for a value nothing else sent to a
    person, so a new field version hides them."""
    def reasons(row: dict) -> list[str]:
        _, rule = apply_project_review(RouteKind.AUTO_ACCEPT, None, review=review or {}, run_id=run_id, company_id=record["company_id"],
                                       field_id=row["field_id"], found=row.get("value") is not None)
        kept = row.get("route_reasons") or []
        return kept if rule is None or rule in kept or NOT_APPLICABLE in kept else [*kept, rule]

    return {**record, "fields": [{**row, "route_reasons": reasons(row)} for row in record.get("fields") or []]}


class RunRead:
    """One finished run as the comparison needs it, keyed by registry company id: its rows, and what it was shown."""

    def __init__(self, run_id: str, run_store: RunStore, settings: Settings) -> None:
        ids = registry_ids(run_store, run_id)
        self.run_id = run_id
        manifest = run_store.load_manifest(run_id)
        review = manifest.params.get("project_review") if manifest else None
        self.records = {ids.get(r["company_id"], r["company_id"]): _with_review_rules(r, review, run_id) for r in run_store.read_results(run_id)}
        self.names = {i: r.get("name") or "" for i, r in self.records.items()}
        self._run_store = run_store
        self._content = content_store_for(settings)
        self._documents: dict[str, Any] = {}

    def traces(self, company_ids: Iterable[str]) -> dict[str, dict]:
        return {i: self._run_store.read_trace(self.run_id, self.records[i]["company_id"]) or {} for i in company_ids}

    def _document(self, company_id: str) -> Any:
        """The one document of the company's record: a checked value names a page, not a document, so with several none counts."""
        if company_id not in self._documents:
            docs = self.records[company_id].get("documents") or []
            one = docs[0] if len(docs) == 1 and docs[0].get("content_key") and docs[0].get("parser_version") else None
            self._documents[company_id] = self._content.lookup(one["content_key"], one["parser_version"]) if one else None
        return self._documents[company_id]

    def page_text(self, company_id: str, page: int) -> str:
        doc = self._document(company_id)
        if doc is None or not 1 <= page <= len(doc.page_breaks or []):
            return ""
        start, end, _ = page_window(doc.full_text, doc.page_breaks, page)
        return doc.full_text[start:end]

    def page_texts(self, company_id: str) -> list[str]:
        """The text of every page of the company's document; empty when it has none or several."""
        doc = self._document(company_id)
        return [self.page_text(company_id, page) for page in range(1, len(doc.page_breaks or []) + 1)] if doc else []

    def page_chars(self, facts: list[CheckedFact]) -> dict[str, dict[int, int]]:
        out: dict[str, dict[int, int]] = {}
        for f in facts:
            if f.page and f.company_id in self.records and self._document(f.company_id) is not None:
                out.setdefault(f.company_id, {})[f.page] = len(self.page_text(f.company_id, f.page).strip())
        return out


def compared(read: RunRead, schema: DataPointSchema, facts: list[CheckedFact]) -> Comparison:
    """The run's rows against the checked values of the companies it read. A company nobody checked is left out."""
    known = {f.company_id for f in facts}
    rows = {i: r.get("fields") or [] for i, r in read.records.items() if i in known}
    mine = [f for f in facts if f.company_id in rows]
    return compare(schema.fields, rows, mine, read.traces(rows), read.page_chars(mine))


def _seconds(manifest: Any) -> float:
    return max(0.0, (datetime.fromisoformat(manifest.updated_at) - datetime.fromisoformat(manifest.created_at)).total_seconds())


def measure(
    run_id: str, schema: DataPointSchema, facts: list[CheckedFact], run_store: RunStore, settings: Settings,
    rows_of: Callable[[dict], list[dict]] | None = None,
) -> tuple[Measured, list[Finding], RunRead]:
    """(the counts, the errors of the learning values, the run as read). `rows_of`: a record's rows as they are to be judged, in
    place of the stored ones."""
    read = RunRead(run_id, run_store, settings)
    if rows_of:
        read.records = {i: {**r, "fields": rows_of(r)} for i, r in read.records.items()}
    learning = [f for f in facts if not f.held_out]
    found = compared(read, schema, learning)
    manifest = run_store.load_manifest(run_id)
    done = Measured(
        run_id=run_id, companies=len({f.company_id for f in learning} & set(read.records)), learning=found.total,
        fields={i: t for i, t in found.fields.items() if t != Tally()}, causes=dict(Counter(f.cause for f in found.findings).most_common()),
        cost_usd=manifest.estimated_cost_usd if manifest else 0.0, seconds=_seconds(manifest) if manifest else 0.0,
        reused_answers=bool(manifest and manifest.params.get("reused_answers")))
    return done, found.findings, read


def newest_run(run_ids: list[str], run_store: RunStore, facts: Callable[[str], list[CheckedFact]]) -> tuple[str, list[CheckedFact]] | None:
    """The newest finished run that read a company with a checked value, and those values. `run_ids`: newest first."""
    for run_id in run_ids:
        manifest = run_store.load_manifest(run_id)
        if manifest is None or manifest.status not in ENDED:
            continue
        ids = registry_ids(run_store, run_id)
        read = {ids.get(c.company_id, c.company_id) for c in run_store.load_companies(run_id) or []}
        values = facts(run_id)
        if any(f.company_id in read for f in values):
            return run_id, values
    return None
