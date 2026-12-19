"""Deterministic ($0) Pre-Flight Batch Check evaluator (Theme Lab Slice 3: AC-4, AC-22).

Computes exact pre-funnel exclusions (from Step 1 ThemeWorkspace rules), Global Layer 1
DB reuse savings ($0), eligible Funnel+LLM counts, pilot sample capping, and batch discount
USD cost estimates before any LLM job is enqueued.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.rd_lab.workspace_store import ThemeWorkspace


class PreFlightCompany(BaseModel):
    company_id: str = Field(min_length=1)
    name: str = ""
    region: str | None = None
    sector: str | None = None
    market_cap_usd_m: float | None = None
    has_reusable_extraction: bool = False
    scope_override: Literal["in", "out"] | None = None


class PreFlightRequest(BaseModel):
    companies: list[PreFlightCompany] = Field(default_factory=list)
    activity_count: int = Field(default=1, ge=1, le=50)
    batch: bool = False
    pilot_sample_size: int | None = Field(default=None, ge=1)
    cost_per_pair_usd: float = Field(default=0.04, ge=0.0)


class PreFlightCompanyImpact(BaseModel):
    company_id: str
    name: str
    status: Literal["entering_funnel", "db_reuse", "excluded_pre_funnel"]
    reason: str


class PreFlightSummary(BaseModel):
    taxonomy_id: str
    total_companies: int
    excluded_pre_funnel: int
    db_reused: int
    entering_funnel: int
    pilot_limited_to: int | None = None
    can_launch: bool
    batch_discount_applied: bool
    estimated_llm_pairs: int
    estimated_cost_usd: float
    saved_cost_usd: float
    impacts: list[PreFlightCompanyImpact]


def _exclusion_reason(workspace: ThemeWorkspace, company: PreFlightCompany) -> str | None:
    if company.scope_override == "out":
        return "Manual scope exclusion"
    if company.scope_override == "in":
        return None
    if company.region and company.region in workspace.regions_excluded:
        return f"Excluded region: {company.region}"
    if company.sector and company.sector in workspace.sectors_excluded:
        return f"Excluded sector: {company.sector}"
    if (
        workspace.market_cap_min_usd_m is not None
        and company.market_cap_usd_m is not None
        and company.market_cap_usd_m < workspace.market_cap_min_usd_m
    ):
        return f"Below min market cap ({workspace.market_cap_min_usd_m:g}M)"
    if (
        workspace.market_cap_max_usd_m is not None
        and company.market_cap_usd_m is not None
        and company.market_cap_usd_m > workspace.market_cap_max_usd_m
    ):
        return f"Above max market cap ({workspace.market_cap_max_usd_m:g}M)"
    return None


def evaluate_preflight(workspace: ThemeWorkspace, req: PreFlightRequest) -> PreFlightSummary:
    """Deterministically evaluate pre-funnel savings and LLM cost for a batch launch (AC-4, AC-22)."""
    impacts: list[PreFlightCompanyImpact] = []
    excluded = 0
    reused = 0
    entering = 0

    for company in req.companies:
        reason = _exclusion_reason(workspace, company)
        if reason is not None:
            excluded += 1
            impacts.append(
                PreFlightCompanyImpact(
                    company_id=company.company_id,
                    name=company.name or company.company_id,
                    status="excluded_pre_funnel",
                    reason=reason,
                )
            )
        elif company.has_reusable_extraction:
            reused += 1
            impacts.append(
                PreFlightCompanyImpact(
                    company_id=company.company_id,
                    name=company.name or company.company_id,
                    status="db_reuse",
                    reason="Reused from Global Layer 1 ($0)",
                )
            )
        else:
            entering += 1
            impacts.append(
                PreFlightCompanyImpact(
                    company_id=company.company_id,
                    name=company.name or company.company_id,
                    status="entering_funnel",
                    reason="Scheduled for Funnel + LLM",
                )
            )

    pilot_limited_to: int | None = None
    effective_entering = entering
    if req.pilot_sample_size is not None and entering > req.pilot_sample_size:
        pilot_limited_to = req.pilot_sample_size
        effective_entering = req.pilot_sample_size

    multiplier = 0.5 if req.batch else 1.0
    unit_cost = req.cost_per_pair_usd * multiplier
    estimated_llm_pairs = effective_entering * req.activity_count
    estimated_cost_usd = round(estimated_llm_pairs * unit_cost, 4)
    saved_companies = excluded + reused
    saved_cost_usd = round(saved_companies * req.activity_count * unit_cost, 4)

    return PreFlightSummary(
        taxonomy_id=workspace.taxonomy_id,
        total_companies=len(req.companies),
        excluded_pre_funnel=excluded,
        db_reused=reused,
        entering_funnel=effective_entering,
        pilot_limited_to=pilot_limited_to,
        can_launch=effective_entering > 0,
        batch_discount_applied=req.batch,
        estimated_llm_pairs=estimated_llm_pairs,
        estimated_cost_usd=estimated_cost_usd,
        saved_cost_usd=saved_cost_usd,
        impacts=impacts,
    )
