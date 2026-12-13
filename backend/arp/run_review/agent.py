"""The run review agent (spec run-review-agent): one model call turns the facts of a finished run into up to five
suggestions for the next run. Code checks every draft and builds its button's request; the model only words it."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from arp.argus.flows import ArgusFlow, FlowStore
from arp.argus.profiles import ProfileSettings, ProfileStore
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.session import require_dsn
from arp.extraction.pipeline import load_run_schema
from arp.extraction.steps import MODES
from arp.llm.factory import build_llm_client
from arp.run_review.facts import FactSet, build_facts
from arp.run_review.store import Action, Evidence, ReviewStore, StoredReview, Suggestion
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldStatus
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)

MAX_DRAFTS_READ = 8
MAX_SUGGESTIONS = 5
MAX_PROMPT = 160_000
MAX_SCHEMA_FIELDS = MAX_COMPANIES = 200
NEW_FIELD_KEYS = ("name", "description", "data_type", "unit", "extraction_instructions", "seed_keywords")
DEFINITION_KEYS = ("description", "extraction_instructions", "seed_keywords")
BERLIN = ZoneInfo("Europe/Berlin")
SYSTEM = (
    "You review a finished extraction run of ARP, a research platform. Suggest at most five changes that would make the "
    "next run of this schema more precise, cheaper or more complete. Cite only the fact ids you are given, in "
    "`evidence`. Propose nothing the facts do not support. Return an empty list when nothing is worth changing. "
    "Kinds: `settings` (only the keys to change, with their new values), `fields` (add_fields and remove_fields), "
    "`definition` (field_id and the changed description, extraction_instructions or seed_keywords), `documents` "
    "(company_key of a company whose documents are missing or unusable).")


class SuggestionDraft(BaseModel):
    kind: Literal["fields", "settings", "definition", "documents"]
    title: str  # cut to 80 characters
    why: str  # cut to 300
    evidence: list[str]  # fact ids, 1 to 5
    expected_effect: str  # cut to 200
    field_id: str | None = None  # definition: the field to change
    company_key: str | None = None  # documents: the company
    settings: dict | None = None  # settings: only the keys that change, with their new values
    add_fields: list[dict] = []  # fields: new field bodies (name, description, data_type, unit, extraction_instructions, seed_keywords), at most 3
    remove_fields: list[str] = []  # fields: field ids to drop, at most 3
    definition: dict | None = None  # definition: any of description, extraction_instructions, seed_keywords


class RunReviewDrafts(BaseModel):
    suggestions: list[SuggestionDraft]  # only the first 8 are read


@dataclass
class Context:
    """What the checks and the actions need, read once per review."""

    settings: Settings
    run_id: str
    facts: FactSet
    schema: DataPointSchema | None
    companies: dict[str, CompanyRef]
    flow: ArgusFlow | None
    day: str  # the Berlin date the review started
    known_models: frozenset[str] = frozenset()  # the models a settings suggestion may name

    def latest_schema(self) -> DataPointSchema | None:
        """The registry's latest version of the run's schema, None when it is gone."""
        if self.schema is None:
            return None
        try:
            return SchemaRegistry(require_dsn(self.settings)).get(self.schema.schema_id)
        except KeyError:
            return None


def _profile_name(base: str, day: str, taken: set[str]) -> str:
    """`<base> · review <day>`, then ` 2`, ` 3` … when taken; at most 60 characters (the base is cut)."""
    for n in itertools.count(1):
        tail = f" · review {day}" + (f" {n}" if n > 1 else "")
        name = base[:60 - len(tail)] + tail
        if name not in taken:
            return name
    raise AssertionError("unreachable")


def _settings_action(ctx: Context, d: SuggestionDraft) -> Action | None:
    allowed = set(ProfileSettings.model_fields) - {"run_review"}
    base = ctx.facts.used
    if not d.settings or not set(d.settings) <= allowed or d.settings.get("model") not in {None, *ctx.known_models}:
        return None
    try:
        new = ProfileSettings.model_validate(base.model_dump() | d.settings)
    except ValidationError:
        return None
    if new == base:
        return None
    taken = {p.name for p in ProfileStore(require_dsn(ctx.settings)).list()}
    name = _profile_name(ctx.facts.profile_name, ctx.day, taken)
    return Action(label=f"Create profile {name}", method="POST", path="/api/argus/profiles",
                  body={"name": name, "settings": new.model_dump()})


def _schema_action(latest: DataPointSchema, fields: list[FieldDefinition]) -> Action | None:
    try:
        body = DataPointSchema.model_validate(latest.model_copy(update={"fields": fields}).model_dump(mode="json"))
    except ValidationError:
        return None  # e.g. a removed field that a derived field needs
    return Action(label=f"Save schema version {latest.version + 1}", method="POST",
                  path=f"/api/extraction/schemas?base_version={latest.version}", body=body.model_dump(mode="json"))


def _fields_action(ctx: Context, d: SuggestionDraft) -> Action | None:
    latest = ctx.latest_schema()
    remove = list(dict.fromkeys(d.remove_fields))
    if latest is None or not (d.add_fields or remove) or len(d.add_fields) > 3 or len(remove) > 3:
        return None
    if not set(remove) <= {f.field_id for f in latest.fields}:
        return None
    seen = {f.name.casefold() for f in latest.fields}
    added = []
    for body in d.add_fields:
        try:
            field = FieldDefinition.model_validate({k: body[k] for k in NEW_FIELD_KEYS if k in body})
        except ValidationError:
            return None
        if not field.name.strip() or field.name.casefold() in seen:
            return None
        seen.add(field.name.casefold())
        added.append(field)
    kept = [f for f in latest.fields if f.field_id not in remove]
    return _schema_action(latest, kept + added) if kept + added else None


def _definition_action(ctx: Context, d: SuggestionDraft) -> Action | None:
    latest = ctx.latest_schema()
    field = next((f for f in latest.fields if f.field_id == d.field_id), None) if latest else None
    if field is None or not d.definition or not set(d.definition) <= set(DEFINITION_KEYS):
        return None
    try:
        new = FieldDefinition.model_validate(
            field.model_dump() | d.definition | {"version": field.version + 1, "status": FieldStatus.DRAFT})
    except ValidationError:
        return None
    if all(getattr(new, k) == getattr(field, k) for k in d.definition):
        return None
    return _schema_action(latest, [new if f.field_id == field.field_id else f for f in latest.fields])


def _documents_action(ctx: Context, d: SuggestionDraft) -> Action | None:
    company = ctx.companies.get(d.company_key or "")
    flow = ctx.flow
    if company is None or flow is None:
        return None
    if flow.source in ("filings", "filings_web"):
        return Action(label=f"Search documents for {company.name}", method="POST",
                      path=f"/api/argus/flows/{flow.flow_id}/documents/find", body={"company_id": company.company_id})
    return Action(label="Open documents of this extraction", method="LINK", path=f"#/argus/{flow.flow_id}/2")


_ACTIONS = {"settings": _settings_action, "fields": _fields_action, "definition": _definition_action,
            "documents": _documents_action}


def _target(d: SuggestionDraft) -> tuple:
    return (d.kind, d.field_id if d.kind == "definition" else d.company_key if d.kind == "documents" else None)


def check_drafts(ctx: Context, drafts: list[SuggestionDraft]) -> tuple[list[Suggestion], int]:
    """The first MAX_SUGGESTIONS of the first MAX_DRAFTS_READ drafts that pass every check, numbered s1…, and how many
    checked drafts were dropped. A draft that passes takes its target (one settings, one fields, one definition per
    field, one documents per company); checking stops once MAX_SUGGESTIONS passed."""
    known = ctx.facts.by_id()
    taken: set[tuple] = set()
    kept: list[Suggestion] = []
    dropped = 0
    for d in drafts[:MAX_DRAFTS_READ]:
        if len(kept) == MAX_SUGGESTIONS:
            break
        ids = list(dict.fromkeys(d.evidence))
        action = None
        if 1 <= len(ids) <= 5 and all(i in known for i in ids) and _target(d) not in taken:
            action = _ACTIONS[d.kind](ctx, d)
        if action is None:
            dropped += 1
            continue
        taken.add(_target(d))
        kept.append(Suggestion(
            id=f"s{len(kept) + 1}", kind=d.kind, title=d.title[:80], why=d.why[:300], expected_effect=d.expected_effect[:200],
            evidence=[Evidence(**known[i].model_dump()) for i in ids], action=action))
    return kept, dropped


def build_prompt(facts: FactSet, schema: DataPointSchema | None, companies: list[CompanyRef]) -> str:
    """The facts, the schema's fields, the settings keys with their values and the companies; at most MAX_PROMPT characters
    (schema fields are dropped from the end when the rest does not fit)."""
    fields = [{"field_id": f.field_id, "name": f.name, "description": f.description[:200],
               "extraction_instructions": f.extraction_instructions[:300], "seed_keywords": f.seed_keywords[:10]}
              for f in (schema.fields if schema else [])[:MAX_SCHEMA_FIELDS]]
    people = [{"company_key": c.company_id, "name": c.name} for c in companies[:MAX_COMPANIES]]

    def text() -> str:
        return (f"Facts, one per line:\n{facts.lines()}\n\nSchema fields:\n{json.dumps(fields, ensure_ascii=False)}\n\n"
                f"Profile settings (key: current value):\n{json.dumps(facts.used.model_dump())}\n\n"
                f"Companies:\n{json.dumps(people, ensure_ascii=False)}\n")

    while len(prompt := text()) > MAX_PROMPT and fields:
        fields.pop()
    return prompt[:MAX_PROMPT]


def _known_models(settings: Settings, run_store: RunStore, run_id: str, used: ProfileSettings) -> frozenset[str]:
    """The models the configuration and this run name: a settings suggestion may pick none other, or the next run fails."""
    manifest = run_store.load_manifest(run_id)
    names = {settings.llm_model, settings.llm_verifier_model, settings.adjudicator_model, settings.vision_model,
             settings.gemini_fallback_model, settings.gemini_fallback_verifier_model, used.model,
             manifest.model, manifest.verifier_model, *manifest.models.values()}
    for mode in MODES.values():
        names |= {mode.llm_model, mode.llm_verifier_model}
    return frozenset(n for n in names if n)


def _context(settings: Settings, run_store: RunStore, run_id: str, facts: FactSet, started_at: str | None) -> Context:
    dsn = require_dsn(settings)
    flow = next((f for f in FlowStore(dsn, settings.runs_dir / "_flows").list() if f.run_id == run_id), None)
    started = datetime.fromisoformat(started_at) if started_at else datetime.now(UTC)
    return Context(settings, run_id, facts, load_run_schema(run_store, run_id),
                   {c.company_id: c for c in run_store.load_companies(run_id) or []}, flow, started.astimezone(BERLIN).date().isoformat(),
                   _known_models(settings, run_store, run_id, facts.used))


def _failed(started: StoredReview, error: str) -> StoredReview:
    return started.model_copy(update={"status": "failed", "finished_at": now_iso(), "error": error})


async def _review(settings: Settings, run_store: RunStore, running: StoredReview) -> StoredReview:
    run_id = running.run_id
    facts = await asyncio.to_thread(build_facts, settings, run_store, run_id)
    ctx = await asyncio.to_thread(_context, settings, run_store, run_id, facts, running.started_at)
    prompt = build_prompt(facts, ctx.schema, list(ctx.companies.values()))
    try:
        drafts, _usage = await build_llm_client(settings).complete_structured(
            system=SYSTEM, prompt=prompt, output_model=RunReviewDrafts, temperature=0, max_tokens=4000)
    except Exception as exc:  # noqa: BLE001 - whatever the model client raises ends this review as failed
        logger.warning("run review of %s: the model could not answer", run_id, exc_info=True)
        return _failed(running, f"The model could not answer: {type(exc).__name__}")
    suggestions, dropped = await asyncio.to_thread(check_drafts, ctx, drafts.suggestions)
    return running.model_copy(update={"status": "done", "finished_at": now_iso(), "suggestions": suggestions,
                                      "dropped": dropped, "looked_at_counts": facts.counts})


async def review_run(settings: Settings, run_store: RunStore, run_id: str) -> StoredReview:
    """Reviews the run and stores the result over the `running` review (the router stores that one first; a direct call
    stores it). Never raises: a failure is stored as a `failed` review."""
    store = ReviewStore(require_dsn(settings))
    running, _ = await asyncio.to_thread(store.start, run_id)
    try:
        review = await _review(settings, run_store, running)
    except Exception as exc:  # noqa: BLE001 - nobody awaits this task; the page shows the error
        logger.exception("run review of %s failed", run_id)
        review = _failed(running, f"The review failed: {type(exc).__name__}")
    await asyncio.to_thread(store.finish, review)
    return review
