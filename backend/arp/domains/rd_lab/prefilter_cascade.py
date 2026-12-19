"""Pre-Funnel Standardized Company Data Rules ($0) & Sequential Cascade (Theme Lab Slice 4: AC-29, AC-30, AC-31).

Evaluates Step 1 exclusion-model metadata (Regions, GICS Sectors, Market Cap Min–Max) followed
sequentially by 10+ composable standardized company data rules — including the first-class
`granular_graph_screen` (100% Rev & CapEx vs. ThemeGraph zero-match filter) with an honest
`pending_step_2` state whenever a theme has no built/synced ThemeGraph yet.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.rd_lab.workspace_store import ThemeWorkspace
from arp.schemas.portfolio import HolderConfig, Portfolio

DataRuleOperator = Literal["gte", "lte", "gt", "lt", "eq", "neq", "in", "not_in", "granular_graph_screen"]
CoverageMode = Literal["rev_capex_100", "rev_100", "rev_capex_95"]


class DataRule(BaseModel):
    rule_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    field: str = Field(min_length=1)
    operator: DataRuleOperator
    value: float | str | list[str] | None = None
    keep_missing: bool = True
    enabled: bool = True
    coverage_mode: CoverageMode = "rev_capex_100"


class CascadeCompany(BaseModel):
    company_id: str = Field(min_length=1)
    name: str = ""
    region: str | None = None
    sector: str | None = None
    market_cap_usd_m: float | None = None
    fields: dict[str, float | str | None] = Field(default_factory=dict)
    rev_coverage_pct: float | None = None
    capex_coverage_pct: float | None = None
    activity_codes: list[str] = Field(default_factory=list)
    capex_activity_codes: list[str] = Field(default_factory=list)


class PreFilterCascadeRequest(BaseModel):
    companies: list[CascadeCompany] = Field(default_factory=list)
    regions_excluded: list[str] | None = None
    sectors_excluded: list[str] | None = None
    market_cap_min_usd_m: float | None = Field(default=None, ge=0.0)
    market_cap_max_usd_m: float | None = Field(default=None, ge=0.0)
    data_rules: list[DataRule] | None = None
    has_graph: bool = False
    graph_dirty: bool = False
    theme_graph_codes: list[str] = Field(default_factory=list)


class CascadeStep(BaseModel):
    step_id: str
    label: str
    kind: Literal["universe", "metadata", "data_rule"]
    status: Literal["applied", "pending_step_2"] = "applied"
    removed_count: int
    remaining_count: int


class PreFilterCascadeResult(BaseModel):
    taxonomy_id: str
    total_companies: int
    final_remaining_count: int
    remaining_company_ids: list[str]
    steps: list[CascadeStep]


class UniverseSourceEntry(BaseModel):
    source_id: str
    kind: Literal["index", "portfolio", "portfolio_union", "saved_universe"]
    name: str
    as_of: str | None = None
    company_count: int | None = None


class UniverseSourcesResponse(BaseModel):
    sources: list[UniverseSourceEntry]


def _coverage_meets_mode(company: CascadeCompany, mode: CoverageMode) -> bool:
    rev = company.rev_coverage_pct
    capex = company.capex_coverage_pct
    if mode == "rev_100":
        return rev is not None and rev >= 100.0
    threshold = 100.0 if mode == "rev_capex_100" else 95.0
    return rev is not None and capex is not None and rev >= threshold and capex >= threshold


def _passes_granular_graph_screen(company: CascadeCompany, rule: DataRule, theme_codes: set[str]) -> bool:
    """Keep issuers unless finest-granularity coverage meets threshold AND zero mapped activities hit ThemeGraph."""
    if not _coverage_meets_mode(company, rule.coverage_mode):
        return True
    codes = set(company.activity_codes)
    if rule.coverage_mode != "rev_100":
        codes |= set(company.capex_activity_codes)
    return not codes.isdisjoint(theme_codes)


def _passes_scalar_rule(company: CascadeCompany, rule: DataRule) -> bool:
    raw = company.fields.get(rule.field)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return rule.keep_missing

    op = rule.operator
    target = rule.value
    if op in ("gte", "lte", "gt", "lt"):
        if not isinstance(raw, (int, float)) or not isinstance(target, (int, float)):
            return rule.keep_missing
        if op == "gte":
            return raw >= target
        if op == "lte":
            return raw <= target
        if op == "gt":
            return raw > target
        return raw < target
    if op == "eq":
        return str(raw).casefold() == str(target).casefold() if isinstance(raw, str) else raw == target
    if op == "neq":
        return str(raw).casefold() != str(target).casefold() if isinstance(raw, str) else raw != target
    if op == "in":
        allowed = {str(x).casefold() for x in (target if isinstance(target, list) else [target])}
        return str(raw).casefold() in allowed
    if op == "not_in":
        blocked = {str(x).casefold() for x in (target if isinstance(target, list) else [target])}
        return str(raw).casefold() not in blocked
    return True


def evaluate_prefilter_cascade(
    workspace: ThemeWorkspace,
    req: PreFilterCascadeRequest,
) -> PreFilterCascadeResult:
    """Evaluate Step 1 exclusion pre-filters and 10+ standardized company data rules sequentially ($0)."""
    regions_excluded = set(req.regions_excluded if req.regions_excluded is not None else workspace.regions_excluded)
    sectors_excluded = set(req.sectors_excluded if req.sectors_excluded is not None else workspace.sectors_excluded)
    min_cap = req.market_cap_min_usd_m if req.market_cap_min_usd_m is not None else workspace.market_cap_min_usd_m
    max_cap = req.market_cap_max_usd_m if req.market_cap_max_usd_m is not None else workspace.market_cap_max_usd_m
    rules = (
        req.data_rules
        if req.data_rules is not None
        else [DataRule.model_validate(r) for r in workspace.data_rules]
    )

    alive = list(req.companies)
    steps: list[CascadeStep] = [
        CascadeStep(
            step_id="universe",
            label="Universe pool",
            kind="universe",
            removed_count=0,
            remaining_count=len(alive),
        )
    ]

    if regions_excluded:
        before = len(alive)
        alive = [c for c in alive if not (c.region and c.region in regions_excluded)]
        steps.append(
            CascadeStep(
                step_id="regions",
                label=f"Regions (excluding {len(regions_excluded)})",
                kind="metadata",
                removed_count=before - len(alive),
                remaining_count=len(alive),
            )
        )

    if sectors_excluded:
        before = len(alive)
        alive = [c for c in alive if not (c.sector and c.sector in sectors_excluded)]
        steps.append(
            CascadeStep(
                step_id="sectors",
                label=f"GICS sectors (excluding {len(sectors_excluded)})",
                kind="metadata",
                removed_count=before - len(alive),
                remaining_count=len(alive),
            )
        )

    if min_cap is not None or max_cap is not None:
        before = len(alive)
        alive = [
            c
            for c in alive
            if c.market_cap_usd_m is None
            or (
                (min_cap is None or c.market_cap_usd_m >= min_cap)
                and (max_cap is None or c.market_cap_usd_m <= max_cap)
            )
        ]
        steps.append(
            CascadeStep(
                step_id="market_cap",
                label="Market cap limits",
                kind="metadata",
                removed_count=before - len(alive),
                remaining_count=len(alive),
            )
        )

    theme_codes = {code.strip() for code in req.theme_graph_codes if code.strip()}
    for rule in rules:
        if not rule.enabled:
            continue
        if rule.operator == "granular_graph_screen":
            if not req.has_graph or req.graph_dirty:
                steps.append(
                    CascadeStep(
                        step_id=rule.rule_id,
                        label=rule.label,
                        kind="data_rule",
                        status="pending_step_2",
                        removed_count=0,
                        remaining_count=len(alive),
                    )
                )
                continue
            before = len(alive)
            alive = [c for c in alive if _passes_granular_graph_screen(c, rule, theme_codes)]
            steps.append(
                CascadeStep(
                    step_id=rule.rule_id,
                    label=rule.label,
                    kind="data_rule",
                    status="applied",
                    removed_count=before - len(alive),
                    remaining_count=len(alive),
                )
            )
        else:
            before = len(alive)
            alive = [c for c in alive if _passes_scalar_rule(c, rule)]
            steps.append(
                CascadeStep(
                    step_id=rule.rule_id,
                    label=rule.label,
                    kind="data_rule",
                    status="applied",
                    removed_count=before - len(alive),
                    remaining_count=len(alive),
                )
            )

    return PreFilterCascadeResult(
        taxonomy_id=workspace.taxonomy_id,
        total_companies=len(req.companies),
        final_remaining_count=len(alive),
        remaining_company_ids=[c.company_id for c in alive],
        steps=steps,
    )


def _count_saved_universe_rows(path: Path) -> int | None:
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text())
            return len(data) if isinstance(data, list) else None
        if path.suffix.lower() == ".csv":
            with path.open(newline="", encoding="utf-8") as fh:
                return max(0, sum(1 for _ in csv.reader(fh)) - 1)
    except (OSError, ValueError):
        return None
    return None


def collect_universe_sources(
    holders: Sequence[HolderConfig],
    portfolios: Sequence[Portfolio],
    universes_dir: Path | None = None,
) -> UniverseSourcesResponse:
    """Aggregate Stored Indices, Stored Portfolios (+ union), and Saved Universes for Step 1 (AC-29)."""
    entries: list[UniverseSourceEntry] = []
    seen_portfolios: set[str] = set()
    portfolio_count = 0

    for h in sorted(holders, key=lambda x: (x.kind != "index", x.name or x.holder_id)):
        if h.kind == "index":
            entries.append(
                UniverseSourceEntry(
                    source_id=f"index:{h.holder_id}",
                    kind="index",
                    name=h.name or h.holder_id,
                    as_of=h.as_of,
                )
            )
        else:
            seen_portfolios.add(h.holder_id)
            portfolio_count += 1
            entries.append(
                UniverseSourceEntry(
                    source_id=f"portfolio:{h.holder_id}",
                    kind="portfolio",
                    name=h.name or h.holder_id,
                    as_of=h.as_of,
                )
            )

    for p in sorted(portfolios, key=lambda x: x.name or x.portfolio_id):
        if p.portfolio_id in seen_portfolios:
            continue
        portfolio_count += 1
        entries.append(
            UniverseSourceEntry(
                source_id=f"portfolio:{p.portfolio_id}",
                kind="portfolio",
                name=p.name or p.portfolio_id,
            )
        )

    if portfolio_count > 1:
        entries.append(
            UniverseSourceEntry(
                source_id="portfolio_union:all",
                kind="portfolio_union",
                name=f"All Stored Portfolios ({portfolio_count} combined)",
            )
        )

    if universes_dir is not None and universes_dir.is_dir():
        for path in sorted(universes_dir.iterdir()):
            if not path.is_file() or path.name.startswith(".") or path.suffix.lower() not in {".csv", ".json"}:
                continue
            entries.append(
                UniverseSourceEntry(
                    source_id=f"universe:{path.name}",
                    kind="saved_universe",
                    name=path.stem.replace("_", " "),
                    company_count=_count_saved_universe_rows(path),
                )
            )

    return UniverseSourcesResponse(sources=entries)
