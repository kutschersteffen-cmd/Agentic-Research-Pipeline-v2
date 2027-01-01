"""The facts of a finished run (spec run-review-agent): numbered, computed by code from the run's values, review
decisions and trace. The model sees only these lines and may cite only their ids."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select

from arp.argus.profiles import ProfileSettings, ProfileStore, standard_settings
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.db.trace_models import ModelCall, RunAttempt, StageEvent
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.review_queue import FINAL_STATES, live_decisions
from arp.platform.trace import STAGES
from arp.review.items import run_items
from arp.schemas.common import CompanyRef, JobStatus
from arp.schemas.review import results_field_key

PROMPT_FACTS_LIMIT = 60_000  # characters of fact lines in the prompt
MAX_NOTES = 20
DECISIONS = ("approve", "correct", "reject", "escalate")
MAX_EARLIER_RUNS = 3
STAGE_LABELS = {"read": "Reading", "find": "Finding", "extract": "Extracting", "check": "Checking", "combine": "Combining"}
LOOKED_AT_LABELS = ("Values", "Review decisions", "Notes from reviewers", "Model calls", "Failed company stages",
                    "Earlier runs with the same schema")
_SYSTEM = Principal(user_id="system", name="system", role="approver")
_FINISHED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


class Fact(BaseModel):
    id: str
    text: str
    href: str | None = None


@dataclass
class StageCost:
    stage: str
    cost: Decimal = Decimal(0)
    calls: int = 0
    seconds: float = 0.0
    failed: int = 0
    fallbacks: int = 0

    @property
    def label(self) -> str:
        return STAGE_LABELS[self.stage]


@dataclass
class FactSet:
    """`facts` are the ones that went into the prompt; `counts` follow LOOKED_AT_LABELS."""

    facts: list[Fact] = field(default_factory=list)
    counts: list[int] = field(default_factory=lambda: [0] * len(LOOKED_AT_LABELS))
    used: ProfileSettings = field(default_factory=standard_settings)  # the settings the run used
    profile_name: str = "Standard"  # the profile the run named, `Standard` when it is gone

    def by_id(self) -> dict[str, Fact]:
        return {f.id: f for f in self.facts}

    def lines(self) -> str:
        return "\n".join(json.dumps({"id": f.id, "text": f.text}, ensure_ascii=False) for f in self.facts)


def money(value: Decimal | float) -> str:
    return f"${Decimal(str(value)):.2f}"


def _cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n]


def stage_costs(dsn: str, run_id: str) -> tuple[list[StageCost], Decimal, int | None]:
    """The newest attempt's model calls by stage (always the five stages, in order), the cost of every attempt's calls,
    and the newest attempt number (None before the run has a trace)."""
    with transaction(dsn) as s:
        newest = s.scalar(select(func.max(RunAttempt.attempt_no)).where(RunAttempt.run_id == run_id))
        total = s.scalar(select(func.coalesce(func.sum(ModelCall.cost_usd), 0)).where(ModelCall.run_id == run_id))
        rows = s.execute(
            select(ModelCall.stage, func.coalesce(func.sum(ModelCall.cost_usd), 0), func.count(), func.coalesce(func.sum(ModelCall.seconds), 0.0),
                   func.count(ModelCall.error), func.count(ModelCall.fallback_from))
            .where(ModelCall.run_id == run_id, ModelCall.attempt_no == newest).group_by(ModelCall.stage)).all()
    by_stage = {r[0]: StageCost(r[0], Decimal(r[1]), r[2], float(r[3]), r[4], r[5]) for r in rows}
    return [by_stage.get(stage, StageCost(stage)) for stage in STAGES], Decimal(total), newest


def recorded_settings(params: dict, base: ProfileSettings) -> ProfileSettings:
    """The settings the run used: its manifest's `params` on top of `base`. `model` and `ocr` always follow the run."""
    used = params.get("settings") or {}
    vision = used.get("vision_fallback_enabled")
    values = {
        "mode": used.get("mode"), "passages_per_field": used.get("evidence_max_chunks"),
        "batch_size": used.get("extraction_group_size"), "send_below_score": used.get("confidence_review_threshold"),
        "cost_limit_usd": params.get("cost_limit_usd"),
        "reading": used.get("evidence_reading"), "pages_per_field": used.get("evidence_max_pages"),
        "read_together": used.get("checked_read_together"), "fields_per_call": used.get("checked_fields_per_call"),
        "ask_again": used.get("checked_ask_again"),
        "second_model": used.get("second_model"), "critical_review": used.get("critical_review"), "quote_match": used.get("grounding_fuzzy_threshold"),
        "tagged_first": used.get("xbrl_facts_enabled"), "vision_model": used.get("vision_model")}
    merged = base.model_dump() | {k: v for k, v in values.items() if v is not None}
    merged["model"] = used.get("llm_model")
    merged["ocr"] = "auto" if vision is None else "always" if vision else "off"
    return ProfileSettings.model_validate(merged)


def base_profile(settings: Settings, params: dict) -> tuple[str, ProfileSettings]:
    """The name and settings of the profile the run named (without ` (changed)`); `Standard` when it is gone."""
    label = (params.get("settings_profile") or "").removesuffix(" (changed)")
    profile = ProfileStore(require_dsn(settings)).get(label) if label else None
    return (profile.name, profile.settings) if profile else ("Standard", standard_settings())


def _missing(results: list[dict]) -> tuple[int, int, Counter]:
    """(values, values without a value, companies with a missing value per field)"""
    total = nulls = 0
    per_field: dict[str, set[str]] = {}
    for record in results:
        for f in record.get("fields", []):
            total += 1
            if f.get("value") is None:
                nulls += 1
                per_field.setdefault(f["field_id"], set()).add(record["company_id"])
    return total, nulls, Counter({k: len(v) for k, v in per_field.items()})


def _decision_facts(run_store: RunStore, run_id: str, results: list[dict], names: dict[str, str], companies: dict[str, str],
                    kinds: dict[str, tuple[str, str]], order: list[str]) -> tuple[list[Fact], list[Fact], int]:
    """(field decision facts, reviewer note facts, number of decisions)"""
    where = {results_field_key(r, f): (r["company_id"], f["field_id"]) for r in results for f in r.get("fields", [])}
    decisions = [d for rows in live_decisions(run_store, run_id).values() for d in rows if d.get("decision") in DECISIONS]
    counts: dict[str, Counter] = {}
    for d in decisions:
        if (hit := where.get(d["item_key"])) is not None:
            counts.setdefault(hit[1], Counter())[d["decision"]] += 1
    per_field = [Fact(id=f"field:{fid}:decisions", text=(
        f"{names[fid]}: {c['approve']} approved, {c['correct']} corrected, {c['reject']} rejected, {c['escalate']} escalated"))
        for fid in order if (c := counts.get(fid))]
    notes: list[Fact] = []
    for d in sorted(decisions, key=lambda d: d.get("decided_at") or "", reverse=True):
        comment = (d.get("comment") or "").strip()
        if not comment or len(notes) == MAX_NOTES:
            continue
        key = d["item_key"]
        if (hit := where.get(key)) is not None:
            what = f"{companies.get(hit[0], hit[0])} · {names.get(hit[1], hit[1])}"
        else:
            name, kind = kinds.get(key, (key, "item"))
            what = f"{name} · {kind}"
        notes.append(Fact(id=f"note:{len(notes) + 1}", text=f'{what}, {d["decision"]}: "{_cut(comment, 200)}"',
                          href=f"#/argus/review/{run_id}/{key}"))
    return per_field, notes, len(decisions)


def _company_facts(dsn: str, run_id: str, attempt: int | None, companies: list[CompanyRef]) -> tuple[list[Fact], list[Fact]]:
    """(failed facts, no-document facts) from the newest attempt's stage events; none without a trace."""
    if attempt is None:
        return [], []
    with transaction(dsn) as s:
        events = s.execute(select(StageEvent.company_key, StageEvent.stage, StageEvent.status, StageEvent.error)
                           .where(StageEvent.run_id == run_id, StageEvent.attempt_no == attempt).order_by(StageEvent.event_id)).all()
    failed = {}
    read = set()
    for key, stage, status, error in events:
        if status == "failed":
            failed.setdefault(key, (stage, error))
        elif stage == "read" and status == "done":
            read.add(key)
    href = lambda key: f"#/argus/inspector/{run_id}/{key}"  # noqa: E731
    return ([Fact(id=f"company:{c.company_id}:failed", href=href(c.company_id), text=(
                f"{c.name}: {failed[c.company_id][0]} failed: {_cut(failed[c.company_id][1] or 'no error text', 200)}"))
             for c in companies if c.company_id in failed],
            [Fact(id=f"company:{c.company_id}:no_document", href=href(c.company_id), text=f"{c.name}: no document was read")
             for c in companies if c.company_id not in read] if events else [])


def _earlier_facts(run_store: RunStore, run_id: str, created_at: str, schema, order: list[str], names: dict[str, str]) -> list[Fact]:
    """Up to three newest finished extraction runs of the same schema created before this one."""
    facts: list[Fact] = []
    seen = 0
    for m in run_store.extraction_runs():  # newest first
        if m.run_id == run_id or m.created_at >= created_at or m.status not in _FINISHED:
            continue
        other = load_run_schema(run_store, m.run_id)
        if other is None or other.schema_id != schema.schema_id:
            continue
        have = {f.field_id for f in other.fields}
        results = run_store.read_results(m.run_id)
        total = len(run_store.load_companies(m.run_id) or results)
        missing = _missing(results)[2]
        facts += [Fact(id=f"earlier:{m.run_id}:{fid}", href=f"#/argus/monitor/{m.run_id}", text=(
            f"Earlier run {m.run_id} ({m.created_at[:10]}): {names[fid]} not reported for {missing[fid]} of {total} companies"))
            for fid in order if fid in have]
        seen += 1
        if seen == MAX_EARLIER_RUNS:
            break
    return facts


def _field_facts(order: list[str], names: dict[str, str], total: int, missing: Counter, open_per_field: Counter) -> tuple[list[Fact], list[Fact]]:
    return ([Fact(id=f"field:{fid}:not_reported", text=f"{names[fid]}: not reported for {missing[fid]} of {total} companies")
             for fid in order if missing[fid]],
            [Fact(id=f"field:{fid}:open_items", text=f"{names[fid]}: {open_per_field[fid]} values wait for review")
             for fid in order if open_per_field[fid]])


def _bounded(facts: list[Fact]) -> list[Fact]:
    """The facts whose lines fit the prompt bound; the first one that does not fit and all later ones are left out."""
    kept, size = [], 0
    for fact in facts:
        size += len(json.dumps({"id": fact.id, "text": fact.text}, ensure_ascii=False)) + 1
        if size > PROMPT_FACTS_LIMIT:
            break
        kept.append(fact)
    return kept


def build_facts(settings: Settings, run_store: RunStore, run_id: str) -> FactSet:
    """The run's facts in the order of the spec; those past the prompt bound are left out."""
    dsn = require_dsn(settings)
    manifest = run_store.load_manifest(run_id)
    schema = load_run_schema(run_store, run_id)
    companies = run_store.load_companies(run_id) or []
    results = run_store.read_results(run_id)
    order = [f.field_id for f in schema.fields] if schema else []
    names = {f.field_id: f.name for f in schema.fields} if schema else {}
    for record in results:  # a field the schema no longer lists keeps the name its row recorded
        for f in record.get("fields", []):
            names.setdefault(f["field_id"], f.get("field_name") or f["field_id"])
            if f["field_id"] not in order:
                order.append(f["field_id"])
    company_names = {r["company_id"]: r.get("name") or r["company_id"] for r in results} | {c.company_id: c.name for c in companies}
    total_companies = len(companies) or len(results)

    items = run_items(run_store, manifest, _SYSTEM)
    open_values = [i for i in items if i.state not in FINAL_STATES and i.kind.value == "value"]
    kinds = {i.item_key: (i.payload.get("name") or i.item_key, i.kind.value) for i in items}
    stages, total_cost, attempt = stage_costs(dsn, run_id)
    profile_name, base = base_profile(settings, manifest.params)
    used = recorded_settings(manifest.params, base)
    values, nulls, missing = _missing(results)
    per_field_decisions, notes, decision_count = _decision_facts(run_store, run_id, results, names, company_names, kinds, order)
    failed, no_document = _company_facts(dsn, run_id, attempt, companies)
    not_reported, open_items = _field_facts(order, names, total_companies, missing, Counter(i.payload.get("field_id") for i in open_values))
    limit = manifest.params.get("cost_limit_usd")

    label = manifest.params.get("settings_profile") or "none"
    cost = Fact(id="run:cost", text=f"Cost {money(total_cost)}") if limit is None else Fact(
        id="run:cost_limit", text=f"Cost {money(total_cost)} of a {money(limit)} limit")
    started_with = run_store.get_input(run_id, "step_settings") or {}  # holds every setting; a run from before the key read passages
    read = {"pages": "whole pages", "checked": "checked numbers and sentences"}.get(
        used.reading or started_with.get("evidence_reading"), f"{used.passages_per_field} passages per field")
    settings_fact = Fact(id="run:settings", text=(
        f"Settings: {label}, quality {used.mode}, {read}, batch size {used.batch_size}, "
        f"send below {used.send_below_score:g}, model {used.model or 'default'}, OCR {used.ocr}"))
    facts = [Fact(id="run:values", text=(f"{values} values in {total_companies} companies; {nulls} not reported, "
                                         f"{len(open_values)} waiting for review"))]
    facts += [cost, settings_fact] if limit is None else [settings_fact, cost]
    facts += not_reported + open_items + per_field_decisions + notes + failed + no_document
    facts += [Fact(id=f"stage:{s.stage}:cost", text=(
        f"{s.label}: {money(s.cost)} in {s.calls} calls, {round(s.seconds)} s, {s.failed} failed calls, {s.fallbacks} fallbacks"))
        for s in stages if s.calls]
    earlier = _earlier_facts(run_store, run_id, manifest.created_at, schema, order, names) if schema else []
    facts = _bounded(facts + earlier)
    counts = [values, decision_count, sum(f.id.startswith("note:") for f in facts),
              sum(s.calls for s in stages), sum(f.id.endswith(":failed") and f.id.startswith("company:") for f in facts),
              len({f.id.split(":")[1] for f in facts if f.id.startswith("earlier:")})]
    return FactSet(facts, counts, used, profile_name)
