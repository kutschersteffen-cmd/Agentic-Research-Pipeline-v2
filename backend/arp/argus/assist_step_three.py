"""Ask ARP on Argus step 3 (spec `argus-assist-review`, slice 1): fields drafted from a message, or advice on the profile.

Both answers are templates, never model wording. Nothing here stores anything: the analyst presses a button, and the
page saves through the existing schema and settings calls."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ValidationError

from arp.argus.assist import AssistAction, AssistCard
from arp.argus.profiles import Profile
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.extraction.schema_builder import draft_schema, remap_rule, suggest_rules
from arp.platform.llm.base import LLMClient
from arp.schemas.common import new_id
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.rules import rule_inputs

TESTS_NAMESPACE = "argus_profile_tests"  # written by the profile test endpoint (plan PR 13); only read here


class GoldenSetResult(BaseModel):
    cases: int
    hits: int
    seconds: float
    cost_usd: float
    ran_at: datetime


def read_results(dsn: str) -> dict[str, GoldenSetResult]:
    """Golden-set results by profile name; a document that does not parse is skipped."""
    out = {}
    for name, doc in JsonDocumentRepo(dsn, TESTS_NAMESPACE).list_items():
        try:
            out[name] = GoldenSetResult(**doc)
        except (ValidationError, TypeError):
            continue
    return out


async def draft_fields(message: str, current: DataPointSchema, llm: LLMClient) -> AssistCard:
    """One `add_field` button per field the message adds to `current`, each with the rules suggested for it.
    Field ids are fresh: the field registry holds ids globally."""
    drafted, _ = await draft_schema(message, llm)
    have = {f.name.strip().casefold() for f in current.fields}
    new_fields = [f for f in drafted.fields if f.name.strip().casefold() not in have]
    if not new_fields:
        return _nothing_drafted()
    temp = {f.field_id: f"fld_new_{i}" for i, f in enumerate(new_fields, 1)}
    with_temp_ids = [f.model_copy(update={"field_id": temp[f.field_id]}) for f in new_fields]
    suggestions, _ = await suggest_rules(current.model_copy(update={"fields": [*current.fields, *with_temp_ids]}), llm)

    known = {f.field_id for f in current.fields} | set(temp.values())  # a rule on a helper field is dropped
    fresh = {t: new_id("fld") for t in temp.values()}
    actions = []
    for field in with_temp_ids:
        rules = [remap_rule(s.rule, fresh) for s in suggestions.rules
                 if s.field_id == field.field_id and set(rule_inputs(s.rule)) <= known]
        actions.append(AssistAction(kind="add_field", label=f"+ Add {field.name}", rules=rules,
                                    field=field.model_copy(update={"field_id": fresh[field.field_id]})))
    n = len(actions)
    names = ", ".join(f.name for f in with_temp_ids)
    template = f"I drafted {n} field{'' if n == 1 else 's'}: {names}. Add the ones you want; nothing is saved until you save the schema."
    return AssistCard(issues=n, actions=actions, template=template, facts={"step": 3, "fields": [f.name for f in with_temp_ids]})


def _nothing_drafted() -> AssistCard:
    template = "I could not draft a new field from that. Name the value and its unit, for example grid capex in EUR m."
    return AssistCard(issues=0, actions=[], template=template, facts={"step": 3, "fields": []})


def _best_other(picked: Profile, profiles: list[Profile], results: dict[str, GoldenSetResult]) -> Profile | None:
    """The other profile with the most golden-set hits (ties: lower cost, then name), if it beats `picked`."""
    ahead = [p for p in profiles if p.name != picked.name and p.name in results and results[p.name].hits > results[picked.name].hits]
    return min(ahead, key=lambda p: (-results[p.name].hits, results[p.name].cost_usd, p.name), default=None)


def _result_line(name: str, r: GoldenSetResult, *, got: bool = False) -> str:
    cost = f"${r.cost_usd:.2f}"
    if got:
        return f"{name} got {r.hits} of {r.cases} in {r.seconds:.0f} s for {cost}."
    return f"{name}: {r.hits} of {r.cases} golden-set cases right in {r.seconds:.0f} s for {cost} ({r.ran_at.date().isoformat()})."


def profile_advice(picked: Profile, profiles: list[Profile], results: dict[str, GoldenSetResult]) -> AssistCard:
    """What the picked profile reads, how it did on the golden set, and a `use_profile` button when another did better."""
    s = picked.settings
    passages = f"up to {s.passages_per_field} passages per field"
    read = {"pages": "whole pages", "passages": passages}.get(s.reading or get_settings().evidence_reading, "checked numbers and sentences")
    parts = [f"{picked.name} reads {read} in {s.mode} mode with {s.model or 'the default model'}."]
    own = results.get(picked.name)
    parts.append(_result_line(picked.name, own) if own else f"No golden-set result is stored for {picked.name} yet.")
    better = _best_other(picked, profiles, results) if own else None
    actions = []
    if better:
        parts.append(_result_line(better.name, results[better.name], got=True))
        actions.append(AssistAction(kind="use_profile", label=f"Use {better.name}", profile=better.name))
    return AssistCard(issues=len(actions), actions=actions, template=" ".join(parts),
                      facts={"step": 3, "profile": picked.name, "better": better.name if better else None})
