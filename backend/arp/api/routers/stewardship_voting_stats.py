"""Voting analytics over the one voting store (spec one-voting-store, slice 2): figures, vote lines and a download of the
same filtered lines. The queries are in `arp.domains.stewardiq.vote_stats`."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import vote_funds, vote_stats, votes_xlsx_report
from arp.domains.stewardiq.vote_stats import VoteFilter

router = APIRouter(prefix="/api/stewardship/voting/votes", tags=["stewardship"], dependencies=[Depends(current_user)])


class Figures(BaseModel):
    meetings: int
    items: int
    voted: int
    against_management: int
    against_pct: float


class StatsRow(Figures):
    key: str
    key2: str | None = None  # only with `then_by`


class Fund(BaseModel):
    fund_id: str
    name: str
    legal_entity: str | None
    meetings: int


class FundGroup(BaseModel):
    name: str
    fund_ids: list[str]


class Stats(BaseModel):
    totals: Figures
    rows: list[StatsRow]


class VoteLine(BaseModel):
    meeting_id: str
    meeting_date: date | None
    company: str
    country: str
    item_id: str
    item_number: str | None
    description: str | None
    categories: list[str]
    proponent: str
    management_recommendation: str | None
    vote: str | None
    against_management: bool
    rationale: str | None
    source: str


class VoteLines(BaseModel):
    total: int
    items: list[VoteLine]


def vote_filter(
    year: list[int] = Query(default=[]), company: list[str] = Query(default=[]), category: list[str] = Query(default=[]),
    country: list[str] = Query(default=[]), region: list[str] = Query(default=[]), sector: list[str] = Query(default=[]),
    source: list[str] = Query(default=[]), proponent: list[str] = Query(default=[]), fund: list[str] = Query(default=[]),
    legal_entity: list[str] = Query(default=[]), against_only: bool = False, q: str | None = None,
    settings: Settings = Depends(settings_dep),
) -> VoteFilter:
    if fund:
        with transaction(require_dsn(settings)) as session:
            if missing := vote_funds.unknown(session, fund):
                raise HTTPException(422, f"Unknown fund: {', '.join(missing)}")
    return VoteFilter(year, company, category, country, region, sector, source, proponent, fund, legal_entity, against_only, q or None)


@router.get("/funds", response_model=list[Fund])
def get_funds(settings: Settings = Depends(settings_dep)) -> list[dict]:
    with transaction(require_dsn(settings)) as session:
        return vote_funds.funds(session)


@router.get("/fund-groups", response_model=list[FundGroup])
def get_fund_groups(settings: Settings = Depends(settings_dep)) -> list[dict]:
    return vote_funds.get_groups(require_dsn(settings))


@router.put("/fund-groups", response_model=list[FundGroup])
def put_fund_groups(groups: list[FundGroup], settings: Settings = Depends(settings_dep)) -> list[dict]:
    names = [g.name.strip() for g in groups]
    if not all(names) or len(set(names)) != len(names):
        raise HTTPException(422, "Fund group names must be filled in and unique")
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        if missing := vote_funds.unknown(session, [i for g in groups for i in g.fund_ids]):
            raise HTTPException(422, f"Unknown fund: {', '.join(missing)}")
    saved = [{"name": n, "fund_ids": g.fund_ids} for n, g in zip(names, groups, strict=True)]
    vote_funds.put_groups(dsn, saved)
    return saved


@router.get("/stats", response_model=Stats)
def get_stats(
    group_by: Literal["year", "category", "country", "region", "sector", "company", "source", "proponent"],
    sort: Literal["items", "against_pct"] = "items",
    limit: int = Query(50, ge=1, le=500),
    then_by: Literal["year", "category", "country", "region", "sector", "company", "source", "proponent"] | None = None,
    then_limit: int = Query(12, ge=1, le=50),
    name: str | None = None,
    flt: VoteFilter = Depends(vote_filter),
    settings: Settings = Depends(settings_dep),
) -> dict:
    if name:
        if group_by != "company":
            raise HTTPException(422, "`name` goes with group_by=company")
        flt.name = name
    if then_by == group_by:
        raise HTTPException(422, "`then_by` must differ from `group_by`")
    with transaction(require_dsn(settings)) as session:
        return vote_stats.stats(session, flt, group_by=group_by, sort=sort, limit=limit, then_by=then_by, then_limit=then_limit)


@router.get("", response_model=VoteLines)
def get_votes(
    limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
    flt: VoteFilter = Depends(vote_filter), settings: Settings = Depends(settings_dep),
) -> dict:  # fmt: skip
    with transaction(require_dsn(settings)) as session:
        return {"total": vote_stats.count_items(session, flt), "items": vote_stats.lines(session, flt, limit=limit, offset=offset)}


@router.get("/export")
def get_export(
    format: Literal["csv", "xlsx"], flt: VoteFilter = Depends(vote_filter), settings: Settings = Depends(settings_dep)
) -> Response:
    with transaction(require_dsn(settings)) as session:
        if vote_stats.count_items(session, flt) > vote_stats.EXPORT_LIMIT:
            raise HTTPException(422, "Too many rows to export; narrow the filters.")
        rows = vote_stats.export_rows(session, flt)
    if format == "csv":
        return Response(vote_stats.to_csv(rows), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="votes.csv"'})
    return Response(
        vote_stats.to_xlsx(rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="votes.xlsx"'},
    )


@router.get("/report")
def get_report(
    format: Literal["xlsx"], group: str | None = None, flt: VoteFilter = Depends(vote_filter), settings: Settings = Depends(settings_dep)
) -> Response:
    """The votes report: a summary per category and one line per item, for all funds or the selected scope."""
    dsn = require_dsn(settings)
    if group:
        saved = next((g for g in vote_funds.get_groups(dsn) if g["name"] == group), None)
        if saved is None:
            raise HTTPException(422, f"Unknown fund group: {group}")
        if not saved["fund_ids"]:
            raise HTTPException(422, f"Fund group has no funds: {group}")
        flt.fund = list(saved["fund_ids"])
    with transaction(dsn) as session:
        if vote_stats.count_items(session, flt) > vote_stats.EXPORT_LIMIT:
            raise HTTPException(422, "Too many rows to export; narrow the filters.")
        content, name = votes_xlsx_report.build(session, flt, group)
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
