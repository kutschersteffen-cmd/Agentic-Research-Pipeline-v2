"""Gathering: a Present brief plus its sources become one house-deck `ReportRequest` (spec presentation-agent, slice 1).

Every figure brought in lands in `datasets` or `qualitative_notes` with its source named, so `lint_deck` and
`check_figures` check the whole deck. The only capabilities run are the three reads in `READS`, at most `MAX_READS`.
"""
from __future__ import annotations

import json
import logging
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from arp.agent import sandbox
from arp.agent.presentation.sources import Source, SourceKind
from arp.agent.read_args import ReadArgError, portfolios_line, resolve_read_args, similar_metrics_suffix
from arp.core.auth import Principal
from arp.platform.cost_tracker import combine_usage
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.reporting.datasets import _build_dataset
from arp.schemas.reporting import (
    DeckSettings,
    LayoutInstructions,
    OutputFormat,
    QuantitativeDataset,
    ReportImageIn,
    ReportRequest,
    RunRef,
)

logger = logging.getLogger(__name__)

READS = ("aggregate_holdings", "query_facts", "query_operations")  # the semantic layer's reads (spec D3, after #68 slice 4)
MAX_READS = 4
TITLE_CHARS = 80
_SCALAR = (str, int, float, bool, type(None))


class PresentationSource(BaseModel):
    kind: SourceKind
    id: str


class PresentationIn(BaseModel):
    prompt: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    profile: Literal["executive", "client_pitch", "committee", "workshop"] | None = None
    purpose: Literal["recommendation", "review", "process", "briefing"] | None = None
    detail: Literal["concise", "balanced", "comprehensive"] | None = None
    max_slides: int | None = Field(default=None, ge=3, le=25)
    theme: Literal["light", "dark"] | None = None
    template_id: str | None = None
    run_refs: list[RunRef] = Field(default_factory=list)
    datasets: list[QuantitativeDataset] = Field(default_factory=list)
    images: list[ReportImageIn] = Field(default_factory=list)
    source: PresentationSource | None = None


class GatherRead(BaseModel):
    capability_id: str
    args: dict[str, Any] = Field(default_factory=dict)


class GatherPlan(BaseModel):
    """The model's choice of read calls for a deck brief."""

    reads: list[GatherRead] = Field(default_factory=list)


_SYSTEM = f"""You help draft a presentation from ARP's own data. Given a deck brief and the data already gathered for
it, name the read calls that would add figures the deck needs, or none. You may only use these capabilities, at most
{MAX_READS} calls in all:
- aggregate_holdings, args {{"metric_id": "<metric id>", "portfolio_ids": ["<portfolio id or name>", ...] | null, "group_by": null | "sector" | "country" | "company_id" | ..., "top_n": null | <only the largest groups>}}
- query_facts, args {{"field_ids": ["<field id>", ...], "company_ids": ["<company id>", ...] | null}}
- query_operations, args {{"target": "issues" | "outputs" | "feeds", "contains": "<text>" | null}}
Companies, portfolios and metrics may be given by name.
Answer {{"reads": []}} when the gathered data already covers the brief."""


def brief_title(prompt: str) -> str:
    """The prompt's first line, cut to 80 characters."""
    return (prompt.strip().splitlines() or [""])[0][:TITLE_CHARS]


def _cell(v: Any) -> Any:
    return v if isinstance(v, _SCALAR) else json.dumps(v, ensure_ascii=False)


# What a slide calls the data of a read, in its footer and chart labels.
_READ_NAME = {"aggregate_holdings": "Portfolio holdings", "query_facts": "ARP company data", "query_operations": "ARP runs and reviews"}


def _dataset(dataset_id: str, rows: list[dict], name: str | None = None) -> QuantitativeDataset:
    header = list(dict.fromkeys(k for r in rows for k in r if k != "provenance"))  # raw JSON, not a deck column
    ds = _build_dataset(name or dataset_id, header, [[_cell(r.get(h)) for h in header] for r in rows])
    ds.dataset_id = dataset_id
    return ds


def _is_rows(v: Any) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(r, dict) for r in v)


def _rows(value: Any) -> tuple[list[dict], dict] | None:
    """The table in `value` and the dict it came from ({} for a bare list): the value itself, else `value["rows"]`,
    else the first key whose value is a list of 1 or more dicts."""
    if _is_rows(value):
        return value, {}
    if not isinstance(value, dict):
        return None
    key = "rows" if _is_rows(value.get("rows")) else next((k for k, v in value.items() if _is_rows(v)), None)
    return (value[key], {k: v for k, v in value.items() if k != key}) if key is not None else None


def _text(head: str, value: Any) -> str:
    return f"{head}\n{value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"


class _Gathered:
    def __init__(self, body: PresentationIn) -> None:
        self.datasets = list(body.datasets)
        self.notes: list[str] = []
        self.run_refs = list(body.run_refs)

    def add_value(self, dataset_id: str, head: str, value: Any, name: str | None = None) -> None:
        found = _rows(value)
        if found is None:
            self.notes.append(_text(head, value))
            return
        rows, rest = found
        self.datasets.append(_dataset(dataset_id, rows, name))
        scalars = [f"{k}: {v}" for k, v in rest.items() if isinstance(v, (str, int, float, bool))]
        if scalars:
            self.notes.append("\n".join([head, *scalars]))

    def add_block(self, block: dict) -> None:
        bid, kind, source = block["id"], block["kind"], block["source"]
        if kind == "table" and isinstance(source, dict) and "live" in source:
            self.notes.append(f"Source: board {bid} (live table, not imported)")
        elif kind == "table" and isinstance(source, dict) and isinstance(source.get("rows"), list):
            cols = source.get("columns") or []
            self.datasets.append(_dataset(f"board_{bid}", [dict(zip(cols, row, strict=False)) for row in source["rows"]]))
        elif kind == "chart" and (values := _chart_values(source)):
            self.datasets.append(_dataset(f"board_{bid}", values))
        else:
            self.notes.append(_text(f"Source: board {bid}", source))

    def add_source(self, source: Source) -> None:
        if source.kind == "ask":
            self.notes.append(_text(f"Source: ask {source.id}", source.answer or ""))
        elif source.kind == "exploration":
            self.add_value(f"exploration_{source.id}", f"Source: exploration {source.id}", source.result, "ARP calculation")
        else:
            known = {r.ref_id for r in self.run_refs}
            self.run_refs += [RunRef(kind="run", ref_id=r) for r in dict.fromkeys(source.run_ids) if r not in known]
        for block in source.blocks:
            self.add_block(block)


def _chart_values(source: Any) -> list[dict] | None:
    data = source.get("data") if isinstance(source, dict) else None
    values = data.get("values") if isinstance(data, dict) else None
    rows = [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []
    return rows or None


def _names_for_ids(value: Any) -> Any:
    """A read's rows with the name in place of the id beside it: a slide never shows a company UUID."""
    found = _rows(value)
    if found is None:
        return value
    rows = []
    for row in found[0]:
        hidden = {id_key for id_key, name_key in (("key", "label"), ("company_id", "company_name")) if row.get(name_key)}
        rows.append({k: v for k, v in row.items() if k not in hidden})
    return {**found[1], "rows": rows}


class _ReadRefused(Exception):
    """A read that ARP refused, e.g. for an unknown metric; the text says why, so that the model can correct it."""


async def _read(capability_id: str, args: dict, principal: Principal) -> Any:
    try:
        input_model = sandbox.sandbox_capabilities()[capability_id].input_model
        if "include_names" in input_model.model_fields:
            args = {"include_names": True, **args}
        named = await run_in_threadpool(resolve_read_args, capability_id, args, principal)
        return _names_for_ids(await sandbox.call_capability(capability_id, input_model.model_validate(named), principal))
    except ReadArgError as exc:
        return f"(read not run: {exc})"
    except sandbox.CapabilityRefused as exc:
        raise _ReadRefused(exc.message) from exc
    except ValidationError as exc:
        return f"(read not run: {exc.errors(include_input=False)[0]['msg']})"
    except Exception as exc:  # noqa: BLE001 -- the deck names the failed read instead of losing the whole brief
        return f"(read failed: {type(exc).__name__})"


async def _plan_reads(body: PresentationIn, g: _Gathered, llm: LLMClient, principal: Principal) -> LLMUsage:
    have = ", ".join(d.dataset_id for d in g.datasets) or "none"
    portfolios = await run_in_threadpool(portfolios_line)
    prompt = (f"Deck brief:\n{body.prompt}\n\nDatasets gathered: {have}\nRuns referenced: {len(g.run_refs)}"
              + (f"\n{portfolios}" if portfolios else ""))
    plan, usage = await llm.complete_structured(system=_SYSTEM, prompt=prompt, output_model=GatherPlan)
    counts: dict[str, int] = {}
    refused = await _run_reads(plan.reads, g, principal, counts)
    if not refused:
        return usage
    again: list[GatherRead] = []
    try:  # once more with the reasons; a deck without these reads is better than none
        reasons = "\n".join([f"- {read.model_dump_json()}: {why}{await run_in_threadpool(similar_metrics_suffix, why)}" for read, why in refused])
        plan_2, usage_2 = await llm.complete_structured(
            system=_SYSTEM, output_model=GatherPlan,
            prompt=f"{prompt}\n\nThese reads did not run. Name only them again, with corrected arguments, or leave them out:\n{reasons}")
        usage = combine_usage(usage, usage_2)
        again = [r for r in plan_2.reads if r not in plan.reads][:len(refused)]
    except Exception:  # noqa: BLE001 -- the first reads stay, and the notes name the refused ones
        logger.warning("the corrected reads of a deck brief could not be planned", exc_info=True)
    left = await _run_reads(again, g, principal, counts)
    if len(again) < len(refused):
        left = refused + left
    for read, why in left:
        counts[read.capability_id] = n = counts.get(read.capability_id, 0) + 1
        g.notes.append(f"Source: {read.capability_id} {n}\n(read not run: {why})")
    return usage


async def _run_reads(reads: list[GatherRead], g: _Gathered, principal: Principal, counts: dict[str, int]) -> list[tuple[GatherRead, str]]:
    """Run the allowed reads into `g`, numbered by `counts` per capability; returns the refused ones and why."""
    refused = []
    for read in [r for r in reads if r.capability_id in READS][:MAX_READS]:
        try:
            value = await _read(read.capability_id, read.args, principal)
        except _ReadRefused as exc:
            refused.append((read, str(exc)))
            continue
        n = counts[read.capability_id] = counts.get(read.capability_id, 0) + 1
        g.add_value(f"{read.capability_id}_{n}", f"Source: {read.capability_id} {n}", value,
                    _READ_NAME[read.capability_id] + (f" {n}" if n > 1 else ""))
    return refused


async def gather(body: PresentationIn, source: Source | None, llm: LLMClient, principal: Principal) -> tuple[ReportRequest, LLMUsage]:
    """The house-deck request for `body`: its own datasets and run refs, then the source's, its Board blocks', and the
    answers of the read calls the model names (one `GatherPlan` call, a second when ARP refused a read)."""
    g = _Gathered(body)
    if source is not None:
        g.add_source(source)
    usage = await _plan_reads(body, g, llm, principal)
    deck = DeckSettings(**{k: v for k in ("profile", "purpose", "detail", "max_slides") if (v := getattr(body, k)) is not None})
    request = ReportRequest(
        title=brief_title(body.prompt), goal=body.prompt, qualitative_notes="\n\n".join(g.notes),
        datasets=g.datasets, run_refs=g.run_refs, deck=deck, images=list(body.images), template_id=body.template_id,
        layout=LayoutInstructions(output_format=OutputFormat.HOUSE_DECK, theme=body.theme or "light"),
    )
    return request, usage
