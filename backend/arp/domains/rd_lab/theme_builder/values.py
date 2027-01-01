"""Reading the values of a theme's schema for the companies of its list (spec theme-lab-values, slice 1).

A run of type `theme_values` reads, for each company that is in the theme or waits for a decision, the values of the activities it
is in, with the Argus extraction. It stores one result row per company: the values it read, each with the report it comes from.
Rows and their decisions are shared by all versions of the theme, because field ids stay the same."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dc_field
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.schema_choice import choice_of_schema
from arp.db.session import require_dsn
from arp.domains.argus import public as argus
from arp.domains.rd_lab.theme_builder import extraction_profile, ratings
from arp.domains.rd_lab.theme_builder.applied import AppliedStore
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.domains.rd_lab.theme_builder.reviews import Reviews
from arp.domains.rd_lab.theme_builder.store import BuilderStore
from arp.domains.rd_lab.workspace_store import ThemeWorkspaceStore
from arp.ingestion.base import filed_by_day
from arp.ingestion.edgar import newest_document, without_later_documents, without_stale_filings
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.batch_runner import run_company_batch
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_new_run
from arp.job_runtime.review_queue import decided_results
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.research.company_links import cited_document
from arp.research.taxonomy_schema import SCHEMA_ORDER
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, SourceDocument, now_iso
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDefinition, ValueState, is_failing
from arp.schemas.taxonomy import Taxonomy
from arp.storage.taxonomy_store import TaxonomyStore

logger = logging.getLogger(__name__)

RUN_TYPE = "theme_values"
LEVELS = ("High", "Medium", "Low", "Unclear")  # a company with one of these ratings, or an open decision, is read
ACTIVE = (JobStatus.PENDING, JobStatus.RUNNING)
READING_VALUES = "ARP is reading the values. Stop that first, or wait."
NOTHING_MISSING = "Every value is read."
RUN_GOING = "A run is going. Wait until it is finished."
NOT_STOPPED = "There is no stopped run to continue."
NOT_RUNNING = "There is no run of the values to stop."
NOT_STARTED = "values_not_started"  # param of a theme run whose run of values did not start: the reason


class StoredCheck(BaseModel):
    """One check of the schema that failed for a value, as the shared pipeline reported it; what it means is worked out when the values are asked for."""

    check_id: str
    layer: int
    severity: str
    detail: str = ""


class StoredEarlier(BaseModel):
    """Another period of the same reading: it serves the comparison with the year before."""

    value: str | float | bool | None = None
    unit: str | None = None
    canonical_value: float | None = None
    canonical_unit: str | None = None
    period_end: str | None = None


class StoredValue(BaseModel):
    """One value a run read, as the run keeps it: the answer of the extraction and the report it comes from."""

    field_id: str
    field_version: int
    activity_id: str | None
    doc_id: str | None
    read_at: str
    value: str | float | bool | None = None
    text: str | None = None
    unit: str | None = None
    period: str | None = None
    quote: str | None = None
    title: str | None = None
    page: int | None = None
    url: str | None = None
    confidence: float = 0.0
    grounded: bool = False
    state: str = ValueState.NOT_FOUND.value
    not_found_reason: str | None = None
    review_reasons: list[str] = Field(default_factory=list)
    conflicting: bool = False
    checks: list[StoredCheck] = Field(default_factory=list)  # the failing checks; a row of an older report has none
    canonical_value: float | None = None  # what the checks need to look at the value again without reading it
    canonical_unit: str | None = None
    period_end: str | None = None
    earlier: list[StoredEarlier] = Field(default_factory=list)  # the other periods of this reading
    asked: str | None = None  # what was asked when it was read (`asked_of`); a field is read again only when this changes
    warnings: list[str] = Field(default_factory=list)  # worked out when the values are shown, never stored
    profile: str | None = None  # the label of the profile it was read with, and what it sends to a person: the row is judged by these (spec theme-lab-extraction-profile)
    send_below: float | None = None
    settings_hash: str | None = None

    def same_answer(self, other: StoredValue) -> bool:
        return (self.value, self.unit, self.period, self.quote) == (other.value, other.unit, other.period, other.quote)


def asked_of(definition: FieldDefinition) -> str:
    """A short fingerprint of what the model is asked for a field: type, unit, allowed values, instruction, search words, document types and the
    entries of the template it gets to see. Limits, rules, group and the like change nothing of it."""
    asked = [definition.data_type.value, definition.unit, definition.allowed_values, definition.extraction_instructions, definition.seed_keywords,
             [t.value for t in definition.source_doc_types], definition.whose, definition.part, definition.part_words, definition.value_kind,
             definition.measured_against, definition.does_not_count]
    return hashlib.sha1(json.dumps(asked, sort_keys=True, default=str).encode()).hexdigest()[:12]  # noqa: S324 - a label, not a secret


def stored_value(
    row: ExtractedField | None, definition: FieldDefinition, activity_id: str | None, doc: SourceDocument, titles: dict[str, str],
    others: list[ExtractedField] | None = None,
) -> StoredValue:
    """What the run keeps of one answer; `row` is None for a field the extraction left out (stored as not stated, so the pair counts as read)."""
    base = {"field_id": definition.field_id, "field_version": definition.version, "activity_id": activity_id, "doc_id": doc.doc_id, "read_at": now_iso(),
            "asked": asked_of(definition)}
    if row is None:
        return StoredValue(**base)
    cited = next((c for c in row.citations if (c.quote or "").strip()), None)
    return StoredValue(
        **base, value=row.value, text=row.raw_value_text, unit=row.unit, period=row.period_text or row.period_end,
        quote=cited.quote if cited else None, title=titles.get(cited.doc_id) if cited else None, page=cited.page if cited else None,
        url=cited_document(cited.model_dump())[1] if cited else None, confidence=row.confidence, grounded=row.grounded, state=row.value_state.value,
        not_found_reason=row.not_found_reason, review_reasons=[str(r) for r in row.review_reasons], conflicting=row.conflicting_sources,
        canonical_value=row.canonical_value, canonical_unit=row.canonical_unit, period_end=row.period_end,
        earlier=[StoredEarlier(value=o.value, unit=o.unit, canonical_value=o.canonical_value, canonical_unit=o.canonical_unit, period_end=o.period_end)
                 for o in (others or [])],
        checks=[StoredCheck(check_id=c.check_id, layer=c.layer, severity=c.severity.value, detail=c.detail) for c in row.checks if is_failing(c)])


def newest_row(rows: list[ExtractedField]) -> ExtractedField | None:
    """Of a field's rows (one for each period) the one with the newest `period_end`, else the first."""
    return max(rows, key=lambda r: r.period_end or "") if rows else None


# --- what is stored ------------------------------------------------------------------------------------------------------


def values_runs(run_store: RunStore, taxonomy_id: str, version: int | None = None) -> list[RunManifest]:
    """The runs of values of the theme, newest first; with `version` only those of that version of the theme."""
    return [m for m in run_store.list_runs(RUN_TYPE) if m.params.get("taxonomy_id") == taxonomy_id and (version is None or m.params.get("taxonomy_version") == version)]


def at_the_limit(theme_runs: list[RunManifest], newest: RunManifest | None) -> bool:
    """The newest theme run used up its limit, so its values were not read, and nobody has started a reading since."""
    return bool(theme_runs) and theme_runs[0].params.get(NOT_STARTED) == "limit" and (newest is None or newest.created_at < theme_runs[0].created_at)


def going(run_store: RunStore, taxonomy_id: str, version: int) -> bool:
    return any(m.status in ACTIVE for m in values_runs(run_store, taxonomy_id, version))


@dataclass
class Stored:
    """The rows of every run of values of the theme: the newest row of each company and field, and what has been read."""

    rows: dict[tuple[str, str], StoredValue]
    read: set[str]  # companies with a result row, also an empty one
    before: dict[tuple[str, str], StoredValue] = dc_field(default_factory=dict)  # the row of the report before: the newest one of another report than `rows` has

    @classmethod
    def of(cls, run_store: RunStore, runs: list[RunManifest]) -> Stored:
        stored = cls({}, set())
        for run in reversed(runs):  # oldest first, so the newer row wins
            for result in run_store.read_results(run.run_id):
                company_id = result["company_id"]
                stored.read.add(company_id)
                for raw in result.get("values") or []:
                    value = StoredValue.model_validate(raw)
                    key = (company_id, value.field_id)
                    if key not in stored.rows or stored.rows[key].read_at <= value.read_at:
                        if key in stored.rows and stored.rows[key].doc_id != value.doc_id:
                            stored.before[key] = stored.rows[key]
                        stored.rows[key] = value
        return stored

    def has(self, company_id: str, definition: FieldDefinition, doc_id: str | None, rated_by: str | None = None) -> bool:
        """A row of this field that was read with what is asked now (limits and rules are not asked), that is no error, from this report (any report when the rating names none). `rated_by`: when the run that
        rated the company was created. A row read after that comes from the newest report there was, also when that is a newer one than the rating names."""
        row = self.rows.get((company_id, definition.field_id))
        same_question = row is not None and (row.field_version == definition.version if row.asked is None else row.asked == asked_of(definition))
        if row is None or not same_question or is_error(row):  # a row from before `asked` counts by the version of the field
            return False
        return doc_id is None or row.doc_id == doc_id or (rated_by is not None and row.read_at > rated_by)


def is_error(value: StoredValue) -> bool:
    return value.not_found_reason in ("extraction_failed", "held")


# --- who and what ---------------------------------------------------------------------------------------------------------


def owner_of(field_id: str, taxonomy_id: str, activity_ids: list[str]) -> str | None:
    """The activity a field belongs to (the longest activity id that fits); None for an "other value"."""
    found = [a for a in activity_ids if field_id.startswith(f"{taxonomy_id}_{a}_")]
    return max(found, key=len) if found else None


def key_of(field_id: str, taxonomy_id: str, activity_id: str | None) -> str | None:
    """The key of a value the code generates (`revenue_pct`), None for an own value."""
    key = field_id.removeprefix(f"{taxonomy_id}_{activity_id}_") if activity_id else None
    return key if key in SCHEMA_ORDER else None


@dataclass
class Plan:
    """What a run of values has to read: for each company the fields that are missing, and the fields read again because they hang together with those."""

    wanted: dict[str, list[str]]
    again: dict[str, list[str]]
    ratings: list[CompanyRating]  # every company whose values are read, also those with nothing missing


def calls_per_activity(
    schema: DataPointSchema | None, taxonomy_id: str, activity_ids: list[str], calls: Callable[[int], int], all_other: bool = False,
) -> int:
    """For the activity with the most fields: `calls(n)` model calls for its n fields (the profile knows how they are read), with the fields of "Other values" added once."""
    if schema is None:
        return 0
    owned: dict[str | None, int] = {}
    for f in schema.fields:
        owner = None if all_other else owner_of(f.field_id, taxonomy_id, activity_ids)
        owned[owner] = owned.get(owner, 0) + 1

    other = owned.pop(None, 0)
    return max((calls(n) for n in owned.values()), default=0) + (calls(other) if other else 0)


class ThemeValues:
    """One version of a theme with its list and its schema: what is read, what is missing, and the run that reads it."""

    def __init__(self, settings: Settings, run_store: RunStore, taxonomy: Taxonomy) -> None:
        self.settings, self.run_store, self.taxonomy = settings, run_store, taxonomy
        self.dsn = require_dsn(settings)
        self.taxonomy_id, self.version = taxonomy.taxonomy_id, taxonomy.version
        self.activity_ids = [a.activity_id for a in taxonomy.theme.activities]

    @property
    def schema_id(self) -> str:
        return f"sch_{self.taxonomy_id}_v{self.version}"

    def schema(self) -> DataPointSchema | None:
        """The newest released schema of the version."""
        try:
            return SchemaRegistry(self.dsn).latest_released(self.schema_id)
        except KeyError:
            return None

    def runs(self) -> list[RunManifest]:
        return ratings.runs_of(self.run_store.list_runs("theme"), self.taxonomy_id, self.version)

    def open_cut_off(self) -> str | None:
        taxonomies, workspaces, builder = TaxonomyStore(self.dsn), ThemeWorkspaceStore.from_dsn(self.dsn), BuilderStore(self.dsn)
        opened = Reviews(self.dsn, taxonomies, workspaces, builder, self.run_store).open_of(self.taxonomy)
        return opened.cut_off if opened else None

    def rated(self) -> list[CompanyRating]:
        """The list the Theme Builder shows now."""
        taxonomies, workspaces, builder = TaxonomyStore(self.dsn), ThemeWorkspaceStore.from_dsn(self.dsn), BuilderStore(self.dsn)
        applied = AppliedStore(self.dsn).get(self.taxonomy_id, self.version)
        runs = self.runs()
        layer = Reviews(self.dsn, taxonomies, workspaces, builder, self.run_store).layer(self.taxonomy, applied, runs, self.settings.evidence_max_chunks)
        return ratings.ratings_now(
            self.run_store, runs, ratings.workspace_of(workspaces, self.taxonomy), applied.left_out() if applied else {}, applied.scope.links if applied else None, layer)

    def candidates(self) -> list[CompanyRating]:
        """The companies whose values are read: a level High, Medium, Low or Unclear, or an open decision. One that only stored data names has no report."""
        return [r for r in self.rated() if (r.rating in LEVELS or r.decision == "open") and r.not_read != "known_only"]

    def activities_of(self, rows: list[CompanyRating]) -> dict[str, set[str]]:
        """For each company the activities whose match puts it in the theme or leaves it open, and always the activity of its rating."""
        found: dict[str, set[str]] = {r.company_id: {r.activity_id} for r in rows}
        for run_id in {r.run_id for r in rows}:
            wanted = {r.company_id: r for r in rows if r.run_id == run_id}
            for result in decided_results(self.run_store, run_id):
                matches = result.get("company_matches") or []
                rating = wanted.get(matches[0]["company_id"]) if matches else None
                if rating is not None:
                    found[rating.company_id] |= {m["activity_id"] for m in ratings._in_matches(matches, rating.decision)}  # noqa: SLF001
        return found

    def chosen(self) -> extraction_profile.Chosen:
        """The profile the values are read with."""
        return extraction_profile.choose(self.dsn, self.taxonomy_id)

    def plan(self, schema: DataPointSchema, stored: Stored, *, everything: bool = False) -> Plan:
        """The pairs of company and field no run of values has a row for, from the company's newest report. With `everything` every value of
        a company that has a report is read again, also those that are not missing."""
        taxonomy_id, wanted, again = self.taxonomy_id, {}, {}
        rows = self.candidates()
        activities = self.activities_of(rows)
        created = {run.run_id: run.created_at for run in self.runs()}
        copied = (choice := choice_of_schema(self.dsn, schema.schema_id, schema.version)) is not None and choice.source == "schema"
        for rating in rows:
            fields = [f for f in schema.fields if (owner := None if copied else owner_of(f.field_id, taxonomy_id, self.activity_ids)) is None or owner in activities[rating.company_id]]
            doc = rating.report.doc_id if rating.report else None
            if rating.report is None and rating.company_id in stored.read:
                continue
            missing = {f.field_id for f in fields if not stored.has(rating.company_id, f, doc, created.get(rating.run_id))}
            if everything and fields:
                wanted[rating.company_id], again[rating.company_id] = [f.field_id for f in fields], []
            elif missing:  # a rule that names another value is checked with the stored one: nothing is read together any more
                wanted[rating.company_id], again[rating.company_id] = [f.field_id for f in fields if f.field_id in missing], []
        return Plan(wanted, again, rows)

    def companies(self, plan: Plan) -> list[CompanyRef]:
        """The refs of the companies to read, from the runs that rated them (a review can keep a row of an older version) and those of the version."""
        known: dict[str, CompanyRef] = {}
        for run_id in dict.fromkeys([*(r.run_id for r in plan.ratings), *(run.run_id for run in self.runs())]):
            known |= {c.company_id: c for c in self.run_store.load_companies(run_id) or []}
        return [known[c] for c in plan.wanted if c in known]

    def start(
        self, plan: Plan, schema: DataPointSchema, *, theme_run: RunManifest | None, cost_limit_usd: float | None, cut_off: str | None,
        started_by: tuple[str, str] | None = None, everything: bool = False,
    ) -> str:
        """Creates the run of values for `plan` and queues its job; returns its run id. The run keeps the settings of the theme's profile as they are now."""
        refs = self.companies(plan)
        chosen = self.chosen()
        used = chosen.run_settings(self.settings)
        manifest = JobManager(self.run_store).create_run(
            RUN_TYPE,
            {"taxonomy_id": self.taxonomy_id, "taxonomy_version": self.version, "schema_id": schema.schema_id, "schema_version": schema.version,
             "theme_run_id": theme_run.run_id if theme_run else None, "wanted": {c: plan.wanted[c] for c in (r.company_id for r in refs)},
             "again": plan.again, "cut_off": cut_off, "model_choice": chosen.used.mode, "again_all": everything,
             **chosen.run_params(self.settings), "cost_limit_usd": cost_limit_usd},
            len(refs), model=used.llm_model, verifier_model=used.llm_verifier_model, companies=refs)
        self.run_store.put_input(manifest.run_id, "step_settings", argus.StepSettings.effective(used).model_dump(mode="json"))
        if started_by:
            JobManager(self.run_store).set_started_by(manifest.run_id, *started_by)
        enqueue_new_run(self.run_store, manifest.run_id, self.settings)
        return manifest.run_id


def read_after_theme_run(settings: Settings, run_store: RunStore, run_id: str) -> str | None:
    """The step after a theme run that has the switch on: the run of values for what is missing. Nothing for a run that was stopped or failed,
    or one that has its run of values already (a repeated job). The limit of the theme run covers both runs: the values get what is left."""
    manifest = run_store.load_manifest(run_id)
    if manifest is None or not manifest.params.get("schema_values") or manifest.status not in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED):
        return None
    with run_store.lock(run_id):  # a start by hand waits, and then sees this one
        return _read_after(settings, run_store, run_id, manifest)


def _read_after(settings: Settings, run_store: RunStore, run_id: str, manifest: RunManifest) -> str | None:
    if any(m.params.get("theme_run_id") == run_id for m in run_store.list_runs(RUN_TYPE)):
        return None
    taxonomy = TaxonomyStore(require_dsn(settings)).get(manifest.params["taxonomy_id"], manifest.params.get("taxonomy_version"))
    if taxonomy is None:
        return None
    if going(run_store, taxonomy.taxonomy_id, taxonomy.version):
        return None
    reading = ThemeValues(settings, run_store, taxonomy)
    if (schema := reading.schema()) is None:
        return None
    limit = manifest.params.get("cost_limit_usd")  # of the theme run; the values get what is left, at most the limit of the profile
    left = None if limit is None else round(limit - manifest.estimated_cost_usd, 6)
    if left is not None and left <= 0:
        manifest.params[NOT_STARTED] = "limit"
        run_store.save_manifest(manifest)
        return None
    plan = reading.plan(schema, Stored.of(run_store, values_runs(run_store, taxonomy.taxonomy_id)))
    if not plan.wanted:
        return None
    cap = reading.chosen().used.cost_limit_usd
    return reading.start(plan, schema, theme_run=manifest, cost_limit_usd=cap if left is None else min(left, cap), cut_off=manifest.params.get("cut_off"))


# --- the run -------------------------------------------------------------------------------------------------------------


@dataclass
class Read:
    """What reading one company gave: its result row, the usage and the cost."""

    row: dict
    usage: LLMUsage
    cost_usd: float


async def read_company(
    company: CompanyRef, schema: DataPointSchema, wanted: list[str], again: set[str], previous: dict[str, StoredValue], owner: Callable[[str], str | None], *,
    registry: DocumentSourceRegistry, llm: LLMClient, verifier_llm: LLMClient | None, settings: Settings, cut_off: str | None, limit: asyncio.Semaphore,
    reading: tuple[str | None, str | None] = (None, None),
) -> Read:
    """One company: its documents as the matching fetches and filters them, then the values. A field that is read again only because it hangs together
    with another one replaces its stored row only when the answer changed, so a decision on it stays."""
    with filed_by_day(cut_off):
        fetched = await registry.fetch_all(company)
    documents = without_later_documents(without_stale_filings(fetched), cut_off)
    newest = newest_document(documents)
    result = {"company_id": company.company_id, "values": [], "read_at": datetime.now(UTC).isoformat()}
    if newest is None:
        if unread := registry.unread_error(company):
            raise unread  # a report that could not be read is an error, not a missing report
        return Read(result, LLMUsage(), 0.0)
    rows, usage, cost = await argus.read_values(
        company, schema, wanted, documents=documents, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=settings, field_limit=limit)
    by_field: dict[str, list[ExtractedField]] = {}
    for row in rows:
        by_field.setdefault(row.field_id, []).append(row)
    titles = {d.doc_id: d.title for d in documents}
    definitions = {f.field_id: f for f in schema.fields}
    for field_id in wanted:
        shown = newest_row(by_field.get(field_id, []))
        stored = stored_value(shown, definitions[field_id], owner(field_id), newest, titles, [r for r in by_field.get(field_id, []) if r is not shown])
        stored.profile, stored.settings_hash = reading
        stored.send_below = settings.confidence_review_threshold if reading[0] else None
        old = previous.get(field_id)
        if field_id in again and old is not None and old.same_answer(stored):
            continue
        result["values"].append(stored.model_dump(mode="json"))
    return Read(result, usage, cost)


async def execute_values_run(
    run_id: str, manifest: RunManifest, companies: list[CompanyRef], *, settings: Settings, run_store: RunStore, llm: LLMClient,
    verifier_llm: LLMClient | None, registry: DocumentSourceRegistry,
) -> str:
    """The stored execution of a run of values (registered for `resume`): the companies side by side, a company's result row at a time."""
    params = manifest.params
    schema = SchemaRegistry(settings.postgres_dsn).get(params["schema_id"], params["schema_version"])
    taxonomy_id = params["taxonomy_id"]
    previous = Stored.of(run_store, [m for m in values_runs(run_store, taxonomy_id) if m.run_id != run_id])
    limit = asyncio.Semaphore(settings.max_concurrent_llm_calls)
    if "settings_profile" not in params:  # a run from before the profiles: eight values to a call, a second model checks
        settings = settings.model_copy(update={"extraction_group_size": 8, "second_model": True})
    reading = (params.get("settings_profile"), params.get("settings_hash"))
    ids = [a.activity_id for a in (TaxonomyStore(settings.postgres_dsn).get(taxonomy_id, params["taxonomy_version"]).theme.activities)]

    async def worker(company: CompanyRef) -> Read:
        wanted = params["wanted"][company.company_id]
        old = {f: previous.rows[(company.company_id, f)] for f in wanted if (company.company_id, f) in previous.rows}
        return await read_company(
            company, schema, wanted, set((params.get("again") or {}).get(company.company_id, ())), old,
            lambda field_id: owner_of(field_id, taxonomy_id, ids), registry=registry, llm=llm,
            verifier_llm=verifier_llm, settings=settings, cut_off=params.get("cut_off"), limit=limit, reading=reading)

    await run_company_batch(
        run_id, companies, run_store=run_store, worker=worker, result_to_json=lambda r: r.row, cost_usd=lambda r: r.cost_usd,
        concurrency=settings.max_concurrent_llm_calls)
    return run_id
