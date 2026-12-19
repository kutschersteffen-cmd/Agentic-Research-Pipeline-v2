"""Slice 6 downstream integration: deduplicated portfolio concentration & StewardIQ cohort handoff (AC-10, AC-24)."""

from __future__ import annotations

import csv
import io
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from arp.domains.rd_lab.workspace_store import ThemeWorkspace

ExposureStatus = Literal["verified", "not_disclosed", "not_yet_run", "failed"]


class PortfolioHolding(BaseModel):
    company_id: str = Field(min_length=1)
    name: str = ""
    weight_pct: float = Field(ge=0.0, le=100.0)


class ThemeCompanyExposure(BaseModel):
    theme_id: str = Field(min_length=1)
    theme_name: str = ""
    company_id: str = Field(min_length=1)
    exposure_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    status: ExposureStatus = "verified"


class PortfolioConcentrationRequest(BaseModel):
    portfolio_name: str = "Portfolio"
    holdings: list[PortfolioHolding] = Field(default_factory=list)
    theme_exposures: list[ThemeCompanyExposure] = Field(default_factory=list)


class ThemeConcentrationBreakdown(BaseModel):
    theme_id: str
    theme_name: str
    matched_issuers: int
    holding_weight_pct: float
    revenue_weighted_pct: float
    unquantified_weight_pct: float


class OverlappingIssuer(BaseModel):
    company_id: str
    name: str
    weight_pct: float
    themes: list[str]
    raw_exposure_sum_pct: float
    capped_exposure_pct: float


class PortfolioConcentrationResult(BaseModel):
    portfolio_name: str
    total_portfolio_weight_pct: float
    quantified_weight_pct: float
    unquantified_weight_pct: float
    deduplicated_holding_weight_pct: float
    raw_sum_holding_weight_pct: float
    deduplicated_revenue_weighted_pct: float
    raw_sum_revenue_weighted_pct: float
    overlap_count: int
    overlapping_issuers: list[OverlappingIssuer]
    per_theme: list[ThemeConcentrationBreakdown]


def compute_portfolio_concentration(
    req: PortfolioConcentrationRequest,
) -> PortfolioConcentrationResult:
    """Compute cross-theme Deduplicated vs. Raw Sum portfolio concentration without double-counting (AC-10).

    Explicitly preserves unquantified holding weight in the denominator instead of dropping or imputing 0%.
    """
    holding_by_id: dict[str, PortfolioHolding] = {}
    for h in req.holdings:
        existing = holding_by_id.get(h.company_id)
        if existing is None:
            holding_by_id[h.company_id] = h
        else:
            holding_by_id[h.company_id] = PortfolioHolding(
                company_id=h.company_id,
                name=existing.name or h.name,
                weight_pct=min(100.0, round(existing.weight_pct + h.weight_pct, 4)),
            )

    total_weight = round(sum(h.weight_pct for h in holding_by_id.values()), 4)

    theme_names: dict[str, str] = {}
    theme_company_map: dict[str, dict[str, ThemeCompanyExposure]] = {}
    company_theme_map: dict[str, dict[str, ThemeCompanyExposure]] = {}

    for exp in req.theme_exposures:
        if exp.company_id not in holding_by_id:
            continue
        theme_names[exp.theme_id] = exp.theme_name or theme_names.get(exp.theme_id, exp.theme_id)
        theme_company_map.setdefault(exp.theme_id, {})[exp.company_id] = exp
        company_theme_map.setdefault(exp.company_id, {})[exp.theme_id] = exp

    per_theme: list[ThemeConcentrationBreakdown] = []
    raw_holding_sum = 0.0
    raw_rev_sum = 0.0

    for theme_id in sorted(theme_company_map):
        by_company = theme_company_map[theme_id]
        matched = 0
        t_holding = 0.0
        t_rev = 0.0
        t_unquant = 0.0
        for cid, exp in by_company.items():
            w = holding_by_id[cid].weight_pct
            if exp.status == "verified" and exp.exposure_pct is not None:
                if exp.exposure_pct > 0.0:
                    matched += 1
                    t_holding += w
                    t_rev += w * (exp.exposure_pct / 100.0)
            else:
                t_unquant += w
        raw_holding_sum += t_holding
        raw_rev_sum += t_rev
        per_theme.append(
            ThemeConcentrationBreakdown(
                theme_id=theme_id,
                theme_name=theme_names[theme_id],
                matched_issuers=matched,
                holding_weight_pct=round(t_holding, 4),
                revenue_weighted_pct=round(t_rev, 4),
                unquantified_weight_pct=round(t_unquant, 4),
            )
        )

    dedup_holding = 0.0
    dedup_rev = 0.0
    quantified_weight = 0.0
    unquantified_weight = 0.0
    overlapping: list[OverlappingIssuer] = []

    for cid, h in holding_by_id.items():
        exposures = list(company_theme_map.get(cid, {}).values())
        verified = [e for e in exposures if e.status == "verified" and e.exposure_pct is not None]
        positive = [e for e in verified if (e.exposure_pct or 0.0) > 0.0]

        if verified:
            quantified_weight += h.weight_pct
        else:
            unquantified_weight += h.weight_pct

        if positive:
            dedup_holding += h.weight_pct
            raw_exp_sum = sum(e.exposure_pct or 0.0 for e in positive)
            capped_exp = min(100.0, raw_exp_sum)
            dedup_rev += h.weight_pct * (capped_exp / 100.0)
            if len(positive) >= 2:
                overlapping.append(
                    OverlappingIssuer(
                        company_id=cid,
                        name=h.name or cid,
                        weight_pct=round(h.weight_pct, 4),
                        themes=sorted(theme_names[e.theme_id] for e in positive),
                        raw_exposure_sum_pct=round(raw_exp_sum, 2),
                        capped_exposure_pct=round(capped_exp, 2),
                    )
                )

    overlapping.sort(key=lambda item: (-item.weight_pct, item.company_id))

    return PortfolioConcentrationResult(
        portfolio_name=req.portfolio_name,
        total_portfolio_weight_pct=total_weight,
        quantified_weight_pct=round(quantified_weight, 4),
        unquantified_weight_pct=round(unquantified_weight, 4),
        deduplicated_holding_weight_pct=round(dedup_holding, 4),
        raw_sum_holding_weight_pct=round(raw_holding_sum, 4),
        deduplicated_revenue_weighted_pct=round(dedup_rev, 4),
        raw_sum_revenue_weighted_pct=round(raw_rev_sum, 4),
        overlap_count=len(overlapping),
        overlapping_issuers=overlapping,
        per_theme=per_theme,
    )


class CohortRow(BaseModel):
    company_id: str = Field(min_length=1)
    name: str = ""
    isin: str = ""
    lei: str = ""
    status: ExposureStatus = "verified"
    exposure: str = ""
    role: str = ""
    provenance: str = ""
    quote: str = ""
    filing_url: str = ""
    mnpi: bool = False
    source_doc_id: str | None = None


class StewardshipCohortRequest(BaseModel):
    rows: list[CohortRow] = Field(default_factory=list)
    allowed_exposures: list[str] = Field(default_factory=list)
    include_not_disclosed: bool = True
    audience: Literal["public", "internal"] = "public"
    campaign_name: str = ""


class StewardshipCohortMember(BaseModel):
    company_id: str
    name: str
    isin: str
    lei: str
    taxonomy_id: str
    version: int
    ratified_at: str | None = None
    exposure: str
    role: str
    provenance: str
    quote: str
    filing_url: str
    mnpi_redacted: bool = False


class DownstreamHandoffLinks(BaseModel):
    steward_url: str
    drivers_url: str
    agent_memo_url: str


class StewardshipCohortResult(BaseModel):
    taxonomy_id: str
    taxonomy_version: int
    ratified_at: str | None = None
    campaign_name: str
    audience: Literal["public", "internal"]
    eligible: list[StewardshipCohortMember]
    excluded_not_yet_run: int
    excluded_other: int
    redacted_count: int
    csv: str
    handoff_links: DownstreamHandoffLinks


def build_stewardship_cohort(
    workspace: ThemeWorkspace,
    req: StewardshipCohortRequest,
) -> StewardshipCohortResult:
    """Build a verified StewardIQ intake cohort + full AC-24 CSV export and downstream handoff links.

    Strictly excludes `not_yet_run` and `failed` rows; redacts MNPI citations on public audience.
    """
    mnpi_docs = set(workspace.mnpi_doc_ids)
    allowed_set = {e.strip().lower() for e in req.allowed_exposures if e.strip()}
    ratified_at_iso = (
        workspace.ratified_at.isoformat().replace("+00:00", "Z")
        if workspace.ratified_at is not None
        else None
    )

    eligible: list[StewardshipCohortMember] = []
    excluded_not_yet_run = 0
    excluded_other = 0
    redacted_count = 0

    for row in req.rows:
        if row.status == "not_yet_run":
            excluded_not_yet_run += 1
            continue
        if row.status == "failed":
            excluded_other += 1
            continue
        if row.status == "not_disclosed":
            if not req.include_not_disclosed:
                excluded_other += 1
                continue
            exposure_label = "Not Disclosed"
        else:
            exposure_label = row.exposure.strip() or "Verified"
            if allowed_set and exposure_label.lower() not in allowed_set:
                excluded_other += 1
                continue

        is_mnpi = row.mnpi or (row.source_doc_id is not None and row.source_doc_id in mnpi_docs)
        if req.audience == "public" and is_mnpi:
            redacted_count += 1
            member = StewardshipCohortMember(
                company_id=row.company_id,
                name=row.name or row.company_id,
                isin=row.isin,
                lei=row.lei,
                taxonomy_id=workspace.taxonomy_id,
                version=workspace.taxonomy_version,
                ratified_at=ratified_at_iso,
                exposure=exposure_label,
                role=row.role,
                provenance="MNPI restricted",
                quote="[REDACTED — MNPI]",
                filing_url="",
                mnpi_redacted=True,
            )
        else:
            member = StewardshipCohortMember(
                company_id=row.company_id,
                name=row.name or row.company_id,
                isin=row.isin,
                lei=row.lei,
                taxonomy_id=workspace.taxonomy_id,
                version=workspace.taxonomy_version,
                ratified_at=ratified_at_iso,
                exposure=exposure_label,
                role=row.role,
                provenance=row.provenance,
                quote=row.quote,
                filing_url=row.filing_url,
                mnpi_redacted=False,
            )
        eligible.append(member)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "ISIN",
            "LEI",
            "taxonomy_id",
            "version",
            "ratified_at",
            "exposure",
            "role",
            "provenance",
            "quote",
            "filing_url",
        ]
    )
    for m in eligible:
        writer.writerow(
            [
                m.isin,
                m.lei,
                m.taxonomy_id,
                m.version,
                m.ratified_at or "",
                m.exposure,
                m.role,
                m.provenance,
                m.quote,
                m.filing_url,
            ]
        )

    tid_q = quote(workspace.taxonomy_id, safe="")
    memo_prompt = quote(
        f"Draft IC memo for theme {workspace.taxonomy_id} v{workspace.taxonomy_version}",
        safe="",
    )
    links = DownstreamHandoffLinks(
        steward_url=f"#/steward?taxonomy_id={tid_q}&version={workspace.taxonomy_version}",
        drivers_url=f"#/drivers?taxonomy_id={tid_q}",
        agent_memo_url=f"#/agent?q={memo_prompt}",
    )

    return StewardshipCohortResult(
        taxonomy_id=workspace.taxonomy_id,
        taxonomy_version=workspace.taxonomy_version,
        ratified_at=ratified_at_iso,
        campaign_name=req.campaign_name.strip() or f"{workspace.taxonomy_id} v{workspace.taxonomy_version} Stewardship",
        audience=req.audience,
        eligible=eligible,
        excluded_not_yet_run=excluded_not_yet_run,
        excluded_other=excluded_other,
        redacted_count=redacted_count,
        csv=buf.getvalue(),
        handoff_links=links,
    )


__all__ = [
    "CohortRow",
    "DownstreamHandoffLinks",
    "ExposureStatus",
    "OverlappingIssuer",
    "PortfolioConcentrationRequest",
    "PortfolioConcentrationResult",
    "PortfolioHolding",
    "StewardshipCohortMember",
    "StewardshipCohortRequest",
    "StewardshipCohortResult",
    "ThemeCompanyExposure",
    "ThemeConcentrationBreakdown",
    "build_stewardship_cohort",
    "compute_portfolio_concentration",
]
