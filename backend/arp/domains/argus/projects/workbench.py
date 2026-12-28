"""The workbench: a dry run of a changed project setup against the current one (spec argus-projects, slice 5).

A dry run is two ordinary trial runs, A (the project as stored) and B (the candidate), on 3 to 5 of its companies. The
rows compare what each variant would do in a released run, so the stored rows are routed again here (`trial=False`, fields
treated as released) and then the variant's review rules are applied. Adopting B makes it the project's."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import String, cast, exists, select

from arp.argus.profiles import ProfileOverrides, ProfileStore, RunParams, resolve, run_params, step_overrides
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects import calibration, store
from arp.domains.argus.projects.gain import Gain, gain_of
from arp.domains.argus.projects.measure import CheckedFact, Measured, RunRead, compared, measure, saved_values
from arp.domains.argus.projects.model import Project, ProjectPatch, ProjectSettings, ReviewRules
from arp.domains.argus.projects.readiness import with_not_ready
from arp.domains.argus.projects.rules import DraftRules, apply_rules, carry_first_audits, changed_fields, check_review_fields
from arp.domains.argus.projects.store import Conflict, Invalid, NotFound
from arp.domains.argus.projects.tools import Tried
from arp.domains.argus.projects.yardstick import Finding, comparable, shown
from arp.extraction.check_report import compare_reference
from arp.extraction.computed import reroute_computed
from arp.extraction.pipeline import _route_and_derive
from arp.extraction.project_review import apply_project_review_rows
from arp.extraction.reference_cases import reference_cases
from arp.extraction.schema_trials import company_refs
from arp.job_runtime.job_manager import JobManager
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import JobStatus, new_id
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldStatus, RouteKind, SchemaRef, is_failing

NAMESPACE = "argus_workbench"
MIN_COMPANIES, MAX_COMPANIES = 3, 5
NOT_APPLICABLE = "not_applicable_by_rule"
VARIANTS = ("A", "B")

StartRun = Callable[[StartRequest], Awaitable[str]]


class Variant(BaseModel):
    """What the candidate changes. `settings` keys are merged over the project's (a null key changes nothing, so a deviation
    cannot be dropped here), `review` replaces them, `rules` is the body of the rules save."""

    model_config = ConfigDict(extra="forbid")

    settings: ProjectSettings | None = None
    rules: DraftRules | None = None
    review: ReviewRules | None = None


class DryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    companies: list[str] = Field(min_length=MIN_COMPANIES, max_length=MAX_COMPANIES, description="Registry company ids of the project's universe.")
    variant: Variant | None = None
    from_proposal: str | None = Field(default=None, description="A proposal of the project's latest finished calibration, used as the variant.")

    @model_validator(mode="after")
    def _one_of_variant_and_proposal(self) -> DryRunRequest:
        if (self.variant is None) == (self.from_proposal is None):
            raise ValueError("Give either variant or from_proposal.")
        return self


class AdoptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant: Literal["B"]


class Candidate(BaseModel):
    """Variant B as the project would become, whole."""

    settings: ProjectSettings
    review: ReviewRules
    schema_ref: SchemaRef | None = Field(default=None, description="Set only when the candidate changes rules: its draft version.")


class Started(BaseModel):
    workbench_id: str
    status: Literal["running"]


class Cell(BaseModel):
    """One variant's value for one company and field."""

    value: str | float | bool | None
    route: str | None
    failed_checks: list[str]


class Reference(BaseModel):
    """A second-reviewed value for the cell, and whether each variant reproduces it."""

    value: str | float | bool | None
    a_matches: bool
    b_matches: bool


class DryRow(BaseModel):
    company_id: str
    company: str
    field_id: str
    field: str
    a: Cell
    b: Cell
    differs: bool
    reference: Reference | None


class Counts(BaseModel):
    values: int
    review: int
    failed: int


class VariantRun(BaseModel):
    run_id: str
    cost_usd: float
    measured: Measured | None = Field(default=None, exclude_if=lambda v: v is None, description="Against the checked values the project learns from; left out without one.")
    counts: Counts | None = Field(description="Null until both runs have finished.")


class DryRun(BaseModel):
    workbench_id: str
    status: Literal["running", "done", "failed"]
    variants: dict[str, VariantRun]
    rows: list[DryRow] = Field(description="Empty until status is done.")
    gain: Gain | None = Field(default=None, description="Whether the candidate is better or only lucky; null until done, without a checked value and when `review_only`.")
    review_only: bool = Field(default=False, description="The candidate changes nothing but the review rules or the limits of a check, so it cannot read more or fewer values right.")


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(settings.postgres_dsn, NAMESPACE)


def merged_settings(stored: ProfileOverrides, change: ProjectSettings | None) -> ProjectSettings:
    return ProjectSettings(**{**stored.model_dump(), **(change.model_dump(exclude_none=True) if change else {})})


# --- starting --------------------------------------------------------------------------------------------------------


def _without_documents(dsn: str, ids: list[str]) -> list[str]:
    """Names of the companies among `ids` that have no indexed document."""
    keys = [uuid.UUID(i) for i in ids]
    with transaction(dsn) as s:
        return list(s.scalars(select(Company.name).where(
            Company.id.in_(keys),
            ~exists().where(Chunk.company_id == cast(Company.id, String), Chunk.chunker_version == CHUNKER_VERSION))))


def _check_request(project: Project, req: DryRunRequest, settings: Settings) -> list[str]:
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    ids = list(dict.fromkeys(req.companies))
    if len(ids) < MIN_COMPANIES:
        raise Invalid(f"Choose {MIN_COMPANIES} to {MAX_COMPANIES} different companies.")
    outside = [i for i in ids if i not in project.universe]
    if outside:
        raise Invalid(f"Not in the project's companies: {', '.join(outside)}.")
    if missing := _without_documents(settings.postgres_dsn, ids):
        raise Invalid(f"{missing[0]} has no indexed documents.")
    return ids


def _draft(registry: SchemaRegistry, project: Project, rules: DraftRules, by: str) -> SchemaRef:
    """The candidate's rules as the next version of the project's schema: unreleased, first audits carried over."""
    ref = project.schema_ref
    base = registry.get(ref.schema_id, ref.version)
    changed = apply_rules(base, rules.fields, rules.object_types)
    if not changed_fields(base, changed):
        return ref
    saved = registry.save(changed)
    carry_first_audits(registry, base, saved, f"{by} (workbench)")
    return SchemaRef(schema_id=saved.schema_id, version=saved.version)


def _proposal(project_id: str, proposal_id: str | None, settings: Settings) -> calibration.Proposal:
    """A proposal of the project's latest finished calibration."""
    try:
        proposals = calibration.latest(project_id, settings).proposals
    except NotFound:
        proposals = []
    found = next((p for p in proposals if p.proposal_id == proposal_id), None)
    if found is None:
        raise Invalid("Unknown proposal.")
    return found


def _start_request(
    project: Project, ref: SchemaRef, overrides: ProfileOverrides, review: dict, wid: str, variant: str,
    companies: list, profiles: ProfileStore,
) -> StartRequest:
    used, label = resolve(profiles, profiles.default().name, overrides)
    params = RunParams(**run_params(used, label), project={
        "project_id": project.project_id, "project_rev": project.rev, "project_review": review, "workbench_id": wid, "variant": variant})
    return StartRequest(
        profile="custom", schema_ref=ref, trial=True, companies=companies, mode=used.mode, step_settings=step_overrides(used),
        profile_params=params)


async def start_dry_run(project_id: str, req: DryRunRequest, by: str, settings: Settings, run_store: RunStore, start: StartRun) -> Started:
    """Saves the candidate's rules as a draft, starts the two trial runs and stores the dry run. `start` starts one run
    and returns its id; the router passes `POST /api/extraction/start`."""
    project = store.get_project(project_id)
    proposal = None if req.variant else _proposal(project_id, req.from_proposal, settings)
    variant = Variant.model_validate(proposal.change) if proposal else req.variant
    ids = _check_request(project, req, settings)
    registry = SchemaRegistry(settings.postgres_dsn)
    profiles = ProfileStore(settings.postgres_dsn)
    candidate_settings = merged_settings(project.settings, variant.settings)
    candidate_review = (variant.review or project.review).model_copy(update={"require_ready": project.review.require_ready})  # the workbench never changes it
    try:
        for overrides in (project.settings, candidate_settings):
            resolve(profiles, profiles.default().name, overrides)  # a settings combination a run would refuse is refused now
    except ValueError as exc:
        raise Invalid(str(exc)) from exc
    check_review_fields(project, candidate_review)
    ref_b = _draft(registry, project, variant.rules, by) if variant.rules else project.schema_ref
    companies = company_refs(ids, settings)
    wid = new_id("wb")
    plan = {"A": (project.schema_ref, project.settings, project.review), "B": (ref_b, candidate_settings, candidate_review)}
    # With `require_ready` a dry run routes as a real run would: the fields that are not ready now go to review in both variants.
    now = with_not_ready(project.review.model_dump(), project_id, None, run_store) or {}
    reviews = {n: {**r.model_dump(), **{k: now[k] for k in ("not_ready_fields",) if k in now}} for n, (_, _, r) in plan.items()}
    runs: dict[str, str] = {}
    try:
        for name, (ref, overrides, _) in plan.items():
            runs[name] = await start(_start_request(project, ref, overrides, reviews[name], wid, name, companies, profiles))
    except Exception:
        for run_id in runs.values():  # no run is left running for a dry run that does not exist
            JobManager(run_store).request_cancel(run_id)
        raise
    candidate = Candidate(settings=candidate_settings, review=candidate_review, schema_ref=ref_b if ref_b != project.schema_ref else None)
    _repo(settings).put(wid, {
        "workbench_id": wid, "project_id": project_id, "project_rev": project.rev, "companies": ids, "started_by": by,
        "started_at": datetime.now(UTC).isoformat(),
        "variants": {n: {"run_id": runs[n], "schema_ref": plan[n][0].model_dump(), "review": reviews[n]} for n in VARIANTS},
        "candidate": candidate.model_dump(mode="json"),
        "change": proposal.change if proposal else variant.model_dump(mode="json", exclude_none=True, exclude_unset=True),
        "proposal": proposal.model_dump(mode="json", include={"kind", "field_id", "sentence"}) if proposal else None})
    return Started(workbench_id=wid, status="running")


# --- reading ---------------------------------------------------------------------------------------------------------


def _record(settings: Settings, project_id: str, wid: str) -> dict:
    doc = _repo(settings).get(wid)
    if doc is None or doc["project_id"] != project_id:
        raise NotFound("Dry run not found.")
    return doc


def _status(doc: dict, run_store: RunStore) -> Literal["running", "done", "failed"]:
    """`failed`: a run failed, was cancelled or is gone, or every company of a run errored. `done`: both runs ended."""
    run_ids = [v["run_id"] for v in doc["variants"].values()]
    statuses = [m.status if (m := run_store.load_manifest(r)) else JobStatus.FAILED for r in run_ids]
    if any(s in (JobStatus.FAILED, JobStatus.CANCELLED) for s in statuses):
        return "failed"
    if not all(s in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED) for s in statuses):
        return "running"
    return "failed" if any(not run_store.read_results(r) and run_store.read_errors(r) for r in run_ids) else "done"


def _routed_rows(schema: DataPointSchema, record: dict, qualities: dict, review: dict, seed: str) -> list[ExtractedField]:
    """The company's rows, routed as a released run would route them, then the review rules.
    A derived row is worked out again from the routed inputs, except one a rule skipped. `seed` takes the place of the run
    id in the review sample, so both variants sample the same values."""
    released = schema.model_copy(update={"fields": [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]})
    derived = {f.field_id for f in schema.fields if f.derived_rule}
    computed = {f.field_id for f in schema.fields if f.computed_from}
    rows, computed_rows = [], []
    for raw in record.get("fields", []):
        row = ExtractedField.model_validate(raw)
        if row.field_id in computed and NOT_APPLICABLE not in row.route_reasons and row.route != "hold":
            computed_rows.append(row)  # routed again below, from the routed inputs
        elif row.field_id not in derived or NOT_APPLICABLE in row.route_reasons:
            rows.append(row)
    all_held = bool(record.get("held_documents")) and not record.get("documents")
    rows = _route_and_derive(released, rows, qualities=qualities, all_held=all_held, trial=False, traces=None)
    rows = apply_project_review_rows(rows, review, run_id=seed, company_id=record["company_id"])
    if computed_rows:
        rows = reroute_computed(released, [*rows, *computed_rows], project_review=review, run_id=seed, company_id=record["company_id"])
    return rows


def _routed(schema: DataPointSchema, record: dict, qualities: dict, review: dict, seed: str) -> dict[str, ExtractedField]:
    """field_id -> the company's latest-period row of `_routed_rows`."""
    latest: dict[str, ExtractedField] = {}
    for r in _routed_rows(schema, record, qualities, review, seed):
        if r.field_id not in latest or (r.period_end or "") > (latest[r.field_id].period_end or ""):
            latest[r.field_id] = r
    return latest


def _cell(row: ExtractedField | None) -> Cell:
    if row is None:
        return Cell(value=None, route=None, failed_checks=[])
    return Cell(value=row.value, route=row.route.value if row.route else None, failed_checks=[c.check_id for c in row.checks if is_failing(c)])


def _by_company(run_store: RunStore, registry: SchemaRegistry, run_id: str, schema: DataPointSchema, review: dict, wid: str) -> dict:
    """registry company id -> field_id -> routed row, for one variant's run."""
    ids = {c.company_id: str(c.entity_id) for c in run_store.load_companies(run_id) or [] if c.entity_id}
    qualities = registry.qualities({(f.field_id, f.version) for f in schema.fields})
    return {ids.get(rec["company_id"], rec["company_id"]): _routed(schema, rec, qualities, review, wid)
            for rec in run_store.read_results(run_id)}


def _counts(by_company: dict, errors: int) -> Counts:
    rows = [r for fields in by_company.values() for r in fields.values()]
    return Counts(values=sum(r.value is not None for r in rows), review=sum(r.route == "review" for r in rows), failed=errors)


def _reference(case: dict | None, a_rows: list[dict], b_rows: list[dict]) -> Reference | None:
    if case is None:
        return None
    found = compare_reference([case], [case["company_id"]], a_rows, b_rows)
    return Reference(value=case["value"], a_matches=found["matched_version"] == 1, b_matches=found["matched_baseline"] == 1)


def _flat(by_company: dict) -> list[dict]:
    return [{"company_id": c, "field_id": f, "period_end": r.period_end, "value": r.value} for c, fields in by_company.items() for f, r in fields.items()]


def _rows(doc: dict, routed: dict, schemas: dict, cases: list[dict], names: dict) -> list[DryRow]:
    """One row per company and field, in the order the companies were chosen. A field B adds comes after A's."""
    fields = [*schemas["A"].fields, *(f for f in schemas["B"].fields if f.field_id not in {x.field_id for x in schemas["A"].fields})]
    a_flat, b_flat = _flat(routed["A"]), _flat(routed["B"])
    rows = []
    for company_id in doc["companies"]:
        for f in fields:
            a, b = routed["A"].get(company_id, {}).get(f.field_id), routed["B"].get(company_id, {}).get(f.field_id)
            cell_a, cell_b = _cell(a), _cell(b)
            period = (a or b).period_end if (a or b) else None
            case = next((c for c in cases if c["company_id"] == company_id and c["field_id"] == f.field_id
                         and c.get("period_end") in (None, period)), None)
            rows.append(DryRow(
                company_id=company_id, company=names.get(company_id, company_id), field_id=f.field_id, field=f.name, a=cell_a, b=cell_b,
                differs=(cell_a.value, cell_a.route) != (cell_b.value, cell_b.route), reference=_reference(case, a_flat, b_flat)))
    return rows


def get_dry_run(project_id: str, wid: str, settings: Settings, run_store: RunStore) -> DryRun:
    doc = _record(settings, project_id, wid)
    status = _status(doc, run_store)
    variants = {n: VariantRun(run_id=v["run_id"], counts=None, cost_usd=m.estimated_cost_usd if (m := run_store.load_manifest(v["run_id"])) else 0.0)
                for n, v in doc["variants"].items()}
    if status != "done":
        return DryRun(workbench_id=wid, status=status, variants=variants, rows=[])
    registry = SchemaRegistry(settings.postgres_dsn)
    schemas = {n: registry.get(**doc["variants"][n]["schema_ref"]) for n in VARIANTS}
    routed = {n: _by_company(run_store, registry, doc["variants"][n]["run_id"], schemas[n], doc["variants"][n]["review"], wid) for n in VARIANTS}
    saved = saved_values(project_id, settings).values
    measured, _ = _compared(doc, schemas, [f for f in saved if not f.held_out], settings, run_store) or ({}, None)
    gain = next(d.get("gain") for d, _ in settled(project_id, settings, run_store) if d["workbench_id"] == wid)
    for n in VARIANTS:
        variants[n].measured = measured.get(n)
        variants[n].counts = _counts(routed[n], len(run_store.read_errors(doc["variants"][n]["run_id"])))
    names = {str(c.id): c.name for c in _companies(settings.postgres_dsn, doc["companies"])}
    set_aside = {f.company_id for f in saved if f.held_out}  # shown without a verdict: only the final check judges them
    cases = [c for c in reference_cases(settings, run_store, doc["variants"]["A"]["schema_ref"]["schema_id"]) if c["company_id"] not in set_aside]
    return DryRun(workbench_id=wid, status=status, variants=variants, rows=_rows(doc, routed, schemas, cases, names), gain=gain,
                  review_only=review_only(doc))


def _learned_from(project_id: str, settings: Settings) -> list[CheckedFact]:
    return [f for f in saved_values(project_id, settings).values if not f.held_out]


def review_only(doc: dict) -> bool:
    """The candidate changes nothing but the review rules or the limits of a check: it reads the same, only who looks at the
    values differs."""
    changes = {part: change for part, change in (doc.get("change") or {}).items() if change}
    rules = changes.pop("rules", {})
    if not rules:
        return set(changes) == {"review"}
    limits_only = set(rules) == {"fields"} and all(
        set(field) == {"check_config"} and set(field["check_config"]) <= set(calibration.BOUNDS) for field in rules["fields"].values())
    return limits_only and set(changes) <= {"review"}


def _compared(
    doc: dict, schemas: dict[str, DataPointSchema], facts: list[CheckedFact], settings: Settings, run_store: RunStore, nth: int = 1,
) -> tuple[dict[str, Measured], Gain] | None:
    """(variant -> what its run got right, the candidate against the present setup); None when nobody checked a value of
    the dry run's companies. `nth`: see `Gain`."""
    mine = [f for f in facts if f.company_id in doc["companies"] and not f.held_out]
    if not mine:
        return None
    registry = SchemaRegistry(settings.postgres_dsn)

    def measured(n: str) -> tuple[Measured, list[Finding], RunRead]:
        """A row is sure when it would not go to a person: routed as in the table, with this variant's review rules."""
        qualities = registry.qualities({(f.field_id, f.version) for f in schemas[n].fields})

        def rows_of(record: dict) -> list[dict]:
            rows = _routed_rows(schemas[n], record, qualities, doc["variants"][n]["review"], doc["workbench_id"])
            return [{**r.model_dump(mode="json"), "review_reasons": [] if r.route == RouteKind.AUTO_ACCEPT else r.route_reasons or ["review"]} for r in rows]

        return measure(doc["variants"][n]["run_id"], schemas[n], mine, run_store, settings, rows_of)

    (now, now_wrong, a), (new, new_wrong, b) = measured("A"), measured("B")
    judged = {f.field_id for f in schemas["A"].fields if comparable(f)}
    facts_a = [f for f in mine if f.field_id in judged and f.company_id in a.records and (f.right or f.company_id in b.records)]
    both = [f for f in facts_a if f.company_id in b.records]
    # A company only the candidate failed to read is a loss, not a company to leave out. Its refused values are left out: not
    # reading them is no gain.
    unread = [Finding(cause="value_missed", company_id=f.company_id, field_id=f.field_id, fact_id=f.fact_id, expected=shown(f.value, f.unit))
              for f in facts_a if f.right and f.company_id not in b.records]
    more_wrong = compared(b, schemas["B"], both).total.sure_wrong - compared(a, schemas["A"], both).total.sure_wrong
    return {"A": now, "B": new}, gain_of(facts_a, now_wrong, [*new_wrong, *unread], more_sure_wrong=more_wrong, nth=nth)


def _nth(doc: dict, docs: list[dict], measured: list[dict]) -> int:
    """Which measured try `doc` is since a change was last adopted. `docs`: all dry runs of the project; `measured`: those that
    count as measured before it, also when they started later."""
    adopted = max((d["adopted_at"] for d in docs if d.get("adopted_at") and d["adopted_at"] < doc["started_at"]), default="")
    return 1 + sum(d["started_at"] > adopted for d in measured)


def settled(project_id: str, settings: Settings, run_store: RunStore) -> list[tuple[dict, Literal["running", "done", "failed"]]]:
    """The project's dry runs with their status, oldest first. What came out is measured once, when a dry run is first read
    after it finished, and kept: a later change of the checked values does not rewrite the log."""
    facts, registry = _learned_from(project_id, settings), SchemaRegistry(settings.postgres_dsn)
    docs = sorted((d for _, d in _repo(settings).list_items(project_id=project_id)), key=lambda d: d["started_at"])
    out = []
    for doc in docs:
        status = _status(doc, run_store)
        if status == "done" and not doc.get("gain") and not review_only(doc) and {f.company_id for f in facts} & set(doc["companies"]):
            schemas = {v: registry.get(**doc["variants"][v]["schema_ref"]) for v in VARIANTS}
            if found := _compared(doc, schemas, facts, settings, run_store, _nth(doc, docs, [d for d in docs if d.get("gain")])):
                doc["gain"] = found[1].model_dump(mode="json")
                _keep(settings, doc["workbench_id"], gain=doc["gain"])
        out.append((doc, status))
    return out


def _keep(settings: Settings, wid: str, **values: object) -> None:
    _repo(settings).update(wid, lambda cur: {**(cur or {}), **values})


def tried_tools(project: Project, schema: DataPointSchema, facts: list[CheckedFact], settings: Settings, run_store: RunStore) -> list[Tried]:
    """The project's finished dry runs of its present setup against the same one with other tools, both measured."""
    out, tried = [], settled(project.project_id, settings, run_store)
    docs = [d for d, _ in tried]
    finished = [d for d, status in tried if status == "done" and not review_only(d)]
    for doc, status in tried:
        if doc["project_rev"] != project.rev or doc["candidate"].get("schema_ref"):
            continue
        now, new = project.settings.model_dump(), Candidate.model_validate(doc["candidate"])
        change = {k: v for k, v in new.settings.model_dump().items() if v != now.get(k)}
        if not change or new.review != project.review or status != "done":
            continue
        # Without a saved checked value the log holds no result; the tries still count, in the order they started.
        nth = doc["gain"]["nth"] if doc.get("gain") else _nth(doc, docs, [d for d in finished if d["started_at"] < doc["started_at"]])
        if found := _compared(doc, dict.fromkeys(VARIANTS, schema), facts, settings, run_store, nth):
            measured, gain = found
            out.append(Tried(workbench_id=doc["workbench_id"], change=change, current=measured["A"], candidate=measured["B"], gain=gain))
    return out


def _companies(dsn: str, ids: list[str]) -> list[Company]:
    with transaction(dsn) as s:
        found = list(s.scalars(select(Company).where(Company.id.in_([uuid.UUID(i) for i in ids]))))
        s.expunge_all()
        return found


# --- adopting --------------------------------------------------------------------------------------------------------


def adopt(project_id: str, wid: str, by: str, settings: Settings, run_store: RunStore) -> Project:
    """B becomes the project's: its settings and review rules replace the stored ones, its rules version is released and
    becomes `schema_ref`. Only a finished dry run of an unchanged project; adopting twice changes nothing."""
    doc = _record(settings, project_id, wid)
    if _status(doc, run_store) != "done":
        raise Conflict("Only a finished dry run can be adopted.")
    doc["candidate"].get("settings", {}).pop("run_review", None)  # a dry run stored before that setting was removed
    candidate = Candidate.model_validate(doc["candidate"])

    def equals_candidate(p: Project) -> bool:
        return (p.settings.model_dump() == candidate.settings.model_dump() and p.review == candidate.review
                and (candidate.schema_ref is None or p.schema_ref == candidate.schema_ref))

    def unchanged(p: Project) -> None:
        if not equals_candidate(p) and p.rev != doc["project_rev"]:
            raise Conflict("The project changed since this dry run.")

    project = store.get_project(project_id)
    unchanged(project)
    if not equals_candidate(project):
        if candidate.schema_ref is not None:
            SchemaRegistry(settings.postgres_dsn).release(candidate.schema_ref.schema_id, candidate.schema_ref.version, released_by=by)
        project = store.update_project(
            project_id, by, patch=ProjectPatch(settings=candidate.settings), review=candidate.review, schema_ref=candidate.schema_ref,
            require=unchanged)
    if not doc.get("adopted_at"):  # also when an earlier call stopped after changing the project
        _keep(settings, wid, adopted_at=datetime.now(UTC).isoformat(), adopted_by=by)
    return project
