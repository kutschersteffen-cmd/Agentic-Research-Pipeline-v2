"""The work of a calibration analysis: what the project's reviewed and checked values say about its rules, its wording and
its tools, as proposals a person tries in the workbench and adopts there. `calibration.py` stores the result; what an error
taught is kept in the findings book (`findings.py`)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from arp.argus.profiles import ProfileStore, app_settings, resolve
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.argus.projects import calibration, store, tries, workbench
from arp.domains.argus.projects.calibration import OpenError, Proposal
from arp.domains.argus.projects.findings import learn
from arp.domains.argus.projects.improve import Idea, unit_ideas, wording_ideas
from arp.domains.argus.projects.measure import (
    REVIEWED,
    Measured,
    RunRead,
    compared,
    measure,
    newest_run,
    reviewed_values,
    saved_values,
)
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.schema_check import SchemaCheck, check_schema
from arp.domains.argus.projects.store import Conflict
from arp.domains.argus.projects.strategies import Known
from arp.domains.argus.projects.tools import tool_ideas
from arp.domains.argus.projects.tries import Try
from arp.domains.argus.projects.yardstick import CheckedFact, Finding
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import DataPointSchema

MAX_ERRORS = 200  # listed; the counts are complete
CURES = {  # the kinds of proposal that can remove an error of this cause
    "page_not_found": {"search_terms"}, "picture_page": set(), "value_missed": {"instruction"}, "wrong_answer": {"instruction"},
    "wrong_year": {"instruction"}, "wrong_value": {"instruction"}, "unit": {"unit_text", "instruction"}, "unsure": {"instruction"}}


@dataclass
class Result:
    """What an analysis found: the keyword arguments of `calibration.finish`."""

    proposals: list[Proposal]
    runs_read: int
    measured: Measured | None = None
    errors: list[OpenError] = field(default_factory=list)
    cost_usd: float = 0.0
    schema_check: SchemaCheck | None = None


def _used(project: Project, settings: Settings):
    """The tools the project reads with now: its own settings over the default profile over the app's."""
    profiles = ProfileStore(require_dsn(settings))
    profile, _ = resolve(profiles, profiles.default().name, project.settings)
    app = app_settings(settings, profile.mode)
    return app.model_copy(update={k: v for k, v in profile.model_dump(include=set(type(app).model_fields)).items() if v is not None})


def _errors(findings: list[Finding], ideas: list[Idea], schema: DataPointSchema, names: dict[str, str], asked: bool) -> list[OpenError]:
    """Every error with what can remove it. `asked`: a model was asked for better wording, so what it left out needs a person."""
    types = {f.field_id: f.object_type for f in schema.fields}
    cured = {(i.kind, field_id) for i in ideas for field_id in (i.change.get("rules") or {}).get("fields") or {}}
    searched = {t for i in ideas for t in (i.change.get("rules") or {}).get("object_types") or {}}

    def fix(f: Finding) -> str:
        if f.cause == "page_not_found" and types.get(f.field_id) in searched:
            return "proposal"
        if any((kind, f.field_id) in cured for kind in CURES[f.cause]):
            return "proposal"
        return "wording" if not asked and f.cause != "unsure" and CURES[f.cause] & {"instruction", "search_terms"} else "person"

    ranked = sorted(findings, key=lambda f: f.cause == "unsure")  # a right value that waits for a person comes last
    return [OpenError(company=names.get(f.company_id) or f.company_id, field_id=f.field_id, cause=f.cause, expected=f.expected, read=f.read,
                      detail=f.detail, fix=fix(f), item_key=f.fact_id.removeprefix(REVIEWED) if f.fact_id.startswith(REVIEWED) else None) for f in ranked]


async def _wording(schema: DataPointSchema, read: RunRead, facts: list[CheckedFact], llm: LLMClient, tried: list[Try]) -> tuple[list[Idea], float]:
    found = await asyncio.to_thread(compared, read, schema, facts)
    return await wording_ideas(schema, found, facts, read.names, read.page_text, llm, lambda fields, kind: tries.told(tried, fields, kind))


async def analyse(
    project: Project, schema: DataPointSchema, cid: str, settings: Settings, run_store: RunStore, llm: LLMClient | None,
) -> Result:
    """The rule proposals from the reviewed runs, then, when the project has checked values, how right its newest run is and
    what would remove its errors. `llm`: asked for better wording; None makes no model call."""
    run_ids = calibration.project_runs(project.project_id, run_store)
    saved = await asyncio.to_thread(lambda: saved_values(project.project_id, settings).values)
    set_aside = {f.company_id for f in saved if f.held_out}
    learning = [f for f in saved if not f.held_out]
    values = await asyncio.to_thread(calibration.read_values, run_ids, {f.field_id for f in schema.fields}, run_store, set_aside)
    result = Result(proposals=calibration.propose(project, schema, values, cid), runs_read=len(run_ids))

    def facts_of(run_id: str) -> list[CheckedFact]:
        """The saved values learned from, and the review decisions on what nobody saved a value for. A company set aside is
        left out whole."""
        have = {(f.company_id, f.field_id) for f in learning}
        return [*learning, *(f for f in reviewed_values(run_id, schema, run_store)
                             if (f.company_id, f.field_id) not in have and f.company_id not in set_aside)]

    newest = await asyncio.to_thread(newest_run, run_ids, run_store, facts_of)
    if newest is None:
        return result
    run_id, facts = newest
    measured, findings, read = await asyncio.to_thread(measure, run_id, schema, facts, run_store, settings)
    ideas = unit_ideas(schema, findings)
    tried = await asyncio.to_thread(tries.log, project.project_id, settings, run_store)
    if llm is not None:
        wording, result.cost_usd = await _wording(schema, read, facts, llm, tried)
        ideas += wording
    compared_tools = await asyncio.to_thread(workbench.tried_tools, project, schema, facts, settings, run_store)
    ideas += tool_ideas(compared_tools, await asyncio.to_thread(_used, project, settings), measured.causes)
    ideas = tries.with_memory(ideas, tried)
    result.proposals += [Proposal(proposal_id=f"{cid}.p{n}", **i.model_dump()) for n, i in enumerate(ideas, start=len(result.proposals) + 1)]
    errors = _errors(findings, ideas, schema, read.names, asked=llm is not None)
    result.measured, result.errors = measured, errors[:MAX_ERRORS]
    known = Known(schema, facts, findings, read)
    await asyncio.to_thread(learn, project, known, {(e.field_id, e.cause): e.fix for e in errors}, run_ids, run_store, settings)
    return result


async def before_reading(schema: DataPointSchema, cid: str, llm: LLMClient) -> Result:
    """The check of the schema's own texts, which needs no run; a new text for an unclear field is a proposal like any other."""
    check, ideas, cost = await check_schema(schema, llm)
    proposals = [Proposal(proposal_id=f"{cid}.p{n}", **i.model_dump()) for n, i in enumerate(ideas, start=1)]
    ids = {p.field_id: p.proposal_id for p in proposals}
    for finding in check.findings:
        finding.proposal_id = ids.get(finding.field_id)
    return Result(proposals=proposals, runs_read=0, cost_usd=cost, schema_check=check)


async def run_job(
    project_id: str, cid: str, settings: Settings, run_store: RunStore, llm: LLMClient | None = None, *, schema_check: bool = False,
) -> None:
    """The job's work. Never raises: a failure is stored on the analysis."""
    dsn = require_dsn(settings)
    try:
        project = await asyncio.to_thread(store.get_project, project_id)
        if project.schema_ref is None:
            raise Conflict("Copy a schema first.")
        ref = project.schema_ref
        schema = await asyncio.to_thread(lambda: SchemaRegistry(dsn).get(ref.schema_id, ref.version))
        if schema_check:
            if llm is None:
                raise ValueError("A schema check needs a model.")
            result = await before_reading(schema, cid, llm)
        else:
            result = await analyse(project, schema, cid, settings, run_store, llm)
    except Exception as exc:  # noqa: BLE001 - shown on the analysis; nobody awaits this job
        await asyncio.to_thread(calibration.finish, dsn, cid, error=f"{type(exc).__name__}: {exc}")
        return
    await asyncio.to_thread(calibration.finish, dsn, cid, **vars(result))
