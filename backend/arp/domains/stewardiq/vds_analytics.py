"""Flexible SQL analytics engine over ISS VDS Postgres tables.

Supports arbitrary filtering across years, countries, meeting types, fund families,
vote directions, policy clauses, and free-text issuer/proposal search, plus
dynamic dimension x multi-metric aggregation for multi-column tables, grouped charts,
and institutional exports.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

from sqlalchemy import case, extract, func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    CompanyModel,
    StwCompanyModel,
    VdsBallotItemModel,
    VdsFundModel,
    VdsMeetingFundModel,
    VdsMeetingModel,
)

Dimension = Literal[
    "year",
    "month",
    "country",
    "meeting_type",
    "fund_family",
    "fund_name",
    "esg_pillar",
    "sponsor",
    "proposal_category",
    "house_vote",
    "policy_clause",
    "company_name",
    "voting_policy",
]
Metric = Literal[
    "unique_meetings",
    "fund_meetings",
    "proposals",
    "votable_proposals",
    "for_rate",
    "dissent_count",
    "dissent_rate",
    "with_rationale",
    "share_pct",
]

ESG_PILLAR_LABELS: dict[str, str] = {
    "E": "E — Environmental",
    "S": "S — Social",
    "G": "G — Governance",
}

METRIC_LABELS: dict[str, str] = {
    "unique_meetings": "Unique Meetings",
    "fund_meetings": "Fund × Meetings",
    "proposals": "Proposals",
    "votable_proposals": "Votable Proposals",
    "for_rate": "Support (FOR %)",
    "dissent_count": "Votes Against Mgmt",
    "dissent_rate": "Dissent Rate (%)",
    "with_rationale": "With Rationale",
    "share_pct": "Share (%)",
}

MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

POLICY_CLAUSE_LABELS: dict[str, str] = {
    "1.1.2": "Insufficient nominee disclosure prior to AGM",
    "1.1.4": "Bundled director elections",
    "1.1.9": "Director overboarding (excessive mandates)",
    "1.1.10": "Incumbent nominee governance / oversight concerns",
    "1.1.11": "Board / committee independence & incumbent accountability",
    "1.1.12": "Incumbent Chair accountability (diversity / ESG)",
    "1.2.8": "Bundled board / management discharge",
    "2.1.2": "Missing clawback / malus remuneration mechanism",
    "3.2.8": "Excessive audit firm tenure",
    "7.2.4": "Share capital / dilution or M&A terms",
}


COMPANY_BASKETS: dict[str, tuple[str, ...]] = {
    "Big Tech (Mag 7)": ("apple", "microsoft", "alphabet", "amazon", "meta platforms", "nvidia", "tesla"),
    "European Banks": ("unicredit", "deutsche bank", "bnp paribas", "banco santander", "ing groep", "intesa sanpaolo", "societe generale", "ubs ", "barclays", "hsbc"),
    "DAX 40 Core": ("siemens", "allianz", "sap ", "deutsche telekom", "deutsche bank", "basf", "mercedes", "bmw", "volkswagen", "munich re", "rwe", "e.on"),
    "Global Energy Majors": ("shell", "totalenergies", "bp ", "exxon", "chevron", "eni ", "equinor"),
}


@dataclass(frozen=True)
class VotingFilter:
    years: tuple[int, ...] = ()
    countries: tuple[str, ...] = ()
    companies: tuple[str, ...] = ()
    sectors: tuple[str, ...] = ()
    company_basket: str | None = None
    meeting_types: tuple[str, ...] = ()
    fund_families: tuple[str, ...] = ()
    fund_ids: tuple[int, ...] = ()
    esg_pillars: tuple[str, ...] = ()
    sponsors: tuple[str, ...] = ()
    proposal_categories: tuple[str, ...] = ()
    house_votes: tuple[str, ...] = ()
    policy_clauses: tuple[str, ...] = ()
    against_only: bool = False
    search: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> VotingFilter:
        if not raw:
            return cls()
        return cls(
            years=tuple(int(y) for y in (raw.get("years") or [])),
            countries=tuple(str(c) for c in (raw.get("countries") or []) if c),
            companies=tuple(str(c) for c in (raw.get("companies") or []) if c),
            sectors=tuple(str(s) for s in (raw.get("sectors") or []) if s),
            company_basket=(str(raw.get("company_basket") or "").strip() or None),
            meeting_types=tuple(str(m) for m in (raw.get("meeting_types") or []) if m),
            fund_families=tuple(str(f) for f in (raw.get("fund_families") or []) if f),
            fund_ids=tuple(int(fid) for fid in (raw.get("fund_ids") or [])),
            esg_pillars=tuple(str(p).upper() for p in (raw.get("esg_pillars") or []) if p),
            sponsors=tuple(str(s) for s in (raw.get("sponsors") or []) if s),
            proposal_categories=tuple(str(c) for c in (raw.get("proposal_categories") or []) if c),
            house_votes=tuple(str(v) for v in (raw.get("house_votes") or []) if v),
            policy_clauses=tuple(str(p) for p in (raw.get("policy_clauses") or []) if p),
            against_only=bool(raw.get("against_only", False)),
            search=(str(raw.get("search") or "").strip() or None),
        )


_NOT_VOTABLE = ("none", "", "do not vote", "did not vote", "not applicable")


def _is_votable(vote: str | None) -> bool:
    """One definition of a votable ballot line for every KPI: a real vote, not a recorded non-vote."""
    return (vote or "").strip().lower() not in _NOT_VOTABLE


def _votable_sql(vote_col: Any) -> Any:
    return vote_col.is_not(None) & func.lower(func.trim(vote_col)).notin_(_NOT_VOTABLE)


def _without_ballot_filters(flt: VotingFilter) -> VotingFilter:
    return replace(
        flt, esg_pillars=(), sponsors=(), proposal_categories=(), house_votes=(), policy_clauses=(), against_only=False, search=None
    )


def _sector_or_basket_conds(flt: VotingFilter) -> list[Any]:
    conds: list[Any] = []
    if flt.company_basket and flt.company_basket in COMPANY_BASKETS:
        kws = COMPANY_BASKETS[flt.company_basket]
        conds.append(or_(*(VdsMeetingModel.company_name.ilike(f"%{kw}%") for kw in kws)))
    if flt.sectors:
        sec_kws: list[str] = []
        for sec_name, kws in SECTOR_KEYWORDS:
            if sec_name in flt.sectors:
                sec_kws.extend(kws)
        if sec_kws:
            conds.append(or_(*(VdsMeetingModel.company_name.ilike(f"%{kw}%") for kw in sec_kws)))
    return conds


def _ballot_item_conds(flt: VotingFilter) -> list[Any]:
    """The filters that only a ballot line can answer."""
    conds: list[Any] = []
    if flt.esg_pillars:
        conds.append(VdsBallotItemModel.esg_pillar.in_(flt.esg_pillars))
    if flt.sponsors:
        conds.append(VdsBallotItemModel.sponsor.in_(flt.sponsors))
    if flt.proposal_categories:
        conds.append(VdsBallotItemModel.proposal_category.in_(flt.proposal_categories))
    if flt.house_votes:
        conds.append(VdsBallotItemModel.house_vote.in_(flt.house_votes))
    if flt.policy_clauses:
        conds.append(VdsBallotItemModel.policy_clause.in_(flt.policy_clauses))
    if flt.against_only:
        conds.append(VdsBallotItemModel.voted_against_mgmt.is_(True))
    return conds


def _meeting_where(flt: VotingFilter) -> list[Any]:
    conds: list[Any] = []
    item_conds = _ballot_item_conds(flt)
    if item_conds:
        conds.append(VdsMeetingModel.meeting_id.in_(select(VdsBallotItemModel.meeting_id).where(*item_conds)))
    if flt.years:
        conds.append(VdsMeetingModel.year.in_(flt.years))
    if flt.countries:
        conds.append(VdsMeetingModel.country.in_(flt.countries))
    if flt.companies:
        conds.append(VdsMeetingModel.company_name.in_(flt.companies))
    conds.extend(_sector_or_basket_conds(flt))
    if flt.meeting_types:
        conds.append(VdsMeetingModel.meeting_type.in_(flt.meeting_types))
    if flt.fund_families:
        sub = (
            select(VdsMeetingFundModel.meeting_id)
            .join(VdsFundModel, VdsFundModel.fund_id == VdsMeetingFundModel.fund_id)
            .where(VdsFundModel.fund_family_name.in_(flt.fund_families))
        )
        conds.append(VdsMeetingModel.meeting_id.in_(sub))
    if flt.fund_ids:
        sub_f = select(VdsMeetingFundModel.meeting_id).where(VdsMeetingFundModel.fund_id.in_(flt.fund_ids))
        conds.append(VdsMeetingModel.meeting_id.in_(sub_f))
    if flt.search:
        pat = f"%{flt.search}%"
        conds.append(
            or_(
                VdsMeetingModel.company_name.ilike(pat),
                VdsMeetingModel.ticker.ilike(pat),
                VdsMeetingModel.security_id.ilike(pat),
                VdsMeetingModel.country.ilike(pat),
            )
        )
    return conds


def _ballot_where(flt: VotingFilter) -> list[Any]:
    conds: list[Any] = []
    if flt.years:
        conds.append(VdsBallotItemModel.year.in_(flt.years))
    conds.extend(_ballot_item_conds(flt))
    if flt.countries:
        conds.append(VdsMeetingModel.country.in_(flt.countries))
    if flt.companies:
        conds.append(VdsMeetingModel.company_name.in_(flt.companies))
    if flt.meeting_types:
        conds.append(VdsMeetingModel.meeting_type.in_(flt.meeting_types))
    if flt.fund_families:
        sub = (
            select(VdsMeetingFundModel.meeting_id)
            .join(VdsFundModel, VdsFundModel.fund_id == VdsMeetingFundModel.fund_id)
            .where(VdsFundModel.fund_family_name.in_(flt.fund_families))
        )
        conds.append(VdsBallotItemModel.meeting_id.in_(sub))
    if flt.fund_ids:
        sub_f = select(VdsMeetingFundModel.meeting_id).where(VdsMeetingFundModel.fund_id.in_(flt.fund_ids))
        conds.append(VdsBallotItemModel.meeting_id.in_(sub_f))
    conds.extend(_sector_or_basket_conds(flt))
    if flt.search:
        pat = f"%{flt.search}%"
        conds.append(
            or_(
                VdsMeetingModel.company_name.ilike(pat),
                VdsBallotItemModel.proposal_text.ilike(pat),
                VdsBallotItemModel.rationale.ilike(pat),
            )
        )
    return conds


def get_filter_options(session: Session) -> dict[str, list[Any]]:
    """Return all distinct filter values and the full fund registry from Postgres."""
    years = [int(r) for r in session.scalars(select(VdsMeetingModel.year).distinct().order_by(VdsMeetingModel.year.desc()))]
    countries = [r for r in session.scalars(select(VdsMeetingModel.country).distinct().where(VdsMeetingModel.country.is_not(None)).order_by(VdsMeetingModel.country))]
    meeting_types = [r for r in session.scalars(select(VdsMeetingModel.meeting_type).distinct().where(VdsMeetingModel.meeting_type.is_not(None)).order_by(VdsMeetingModel.meeting_type))]
    fund_families = [r for r in session.scalars(select(VdsFundModel.fund_family_name).distinct().where(VdsFundModel.fund_family_name.is_not(None)).order_by(VdsFundModel.fund_family_name))]
    funds = [
        {
            "fund_id": int(f.fund_id),
            "fund_name": f.fund_name,
            "fund_family_name": f.fund_family_name or "Unknown",
        }
        for f in session.scalars(select(VdsFundModel).order_by(VdsFundModel.fund_name.asc()))
    ]
    house_votes = [r for r in session.scalars(select(VdsBallotItemModel.house_vote).distinct().where(VdsBallotItemModel.house_vote.is_not(None)).order_by(VdsBallotItemModel.house_vote))]
    clause_q = (
        select(VdsBallotItemModel.policy_clause)
        .where(VdsBallotItemModel.policy_clause.is_not(None))
        .group_by(VdsBallotItemModel.policy_clause)
        .order_by(func.count().desc())
        .limit(40)
    )
    policy_clauses = [r for r in session.scalars(clause_q)]
    proposal_categories = [
        r
        for r in session.scalars(
            select(VdsBallotItemModel.proposal_category)
            .distinct()
            .where(VdsBallotItemModel.proposal_category.is_not(None))
            .order_by(VdsBallotItemModel.proposal_category)
        )
    ]
    company_q = (
        select(VdsMeetingModel.company_name)
        .where(VdsMeetingModel.company_name.is_not(None))
        .group_by(VdsMeetingModel.company_name)
        .order_by(func.count(VdsMeetingModel.meeting_id).desc(), VdsMeetingModel.company_name.asc())
        .limit(500)
    )
    companies = [r for r in session.scalars(company_q)]
    sectors = [name for name, _ in SECTOR_KEYWORDS]
    company_baskets = list(COMPANY_BASKETS.keys())
    return {
        "years": years,
        "countries": countries,
        "companies": companies,
        "sectors": sectors,
        "company_baskets": company_baskets,
        "meeting_types": meeting_types,
        "fund_families": fund_families,
        "funds": funds,
        "proposal_categories": proposal_categories,
        "house_votes": house_votes,
        "policy_clauses": policy_clauses,
    }


def get_overview(session: Session, flt: VotingFilter) -> dict[str, Any]:
    """Return high-level institutional KPIs for the active filter set."""
    m_conds = _meeting_where(flt)
    m_row = session.execute(
        select(
            func.count(VdsMeetingModel.meeting_id),
            func.coalesce(func.sum(VdsMeetingModel.fund_count), 0),
            func.count(func.distinct(VdsMeetingModel.country)),
        ).where(*m_conds)
    ).one()

    f_sub = select(VdsMeetingModel.meeting_id).where(*m_conds)
    active_funds = int(
        session.scalar(
            select(func.count(func.distinct(VdsMeetingFundModel.fund_id))).where(
                VdsMeetingFundModel.meeting_id.in_(f_sub)
            )
        )
        or 0
    )

    b_conds = _ballot_where(flt)
    votable_expr = case((_votable_sql(VdsBallotItemModel.house_vote), 1), else_=0)
    against_expr = case((VdsBallotItemModel.voted_against_mgmt.is_(True), 1), else_=0)
    rat_expr = case((VdsBallotItemModel.rationale.is_not(None), 1), else_=0)

    b_row = session.execute(
        select(
            func.count(VdsBallotItemModel.id),
            func.coalesce(func.sum(votable_expr), 0),
            func.coalesce(func.sum(against_expr), 0),
            func.coalesce(func.sum(rat_expr), 0),
            func.count(func.distinct(VdsBallotItemModel.meeting_id)),
        )
        .select_from(VdsBallotItemModel)
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
        .where(*b_conds)
    ).one()

    votable = int(b_row[1] or 0)
    dissent = int(b_row[2] or 0)
    return {
        "unique_meetings": int(m_row[0] or 0),
        "fund_meetings": int(m_row[1] or 0),
        "countries": int(m_row[2] or 0),
        "active_funds": active_funds,
        "ballot_meetings": int(b_row[4] or 0),
        "proposals": int(b_row[0] or 0),
        "votable_proposals": votable,
        "dissent_count": dissent,
        "dissent_rate_pct": round((dissent / votable) * 100.0, 2) if votable else 0.0,
        "with_rationale": int(b_row[3] or 0),
    }


def _format_label(dimension: Dimension, raw_lbl: Any) -> str:
    if dimension == "month":
        return MONTH_NAMES[max(1, min(12, int(raw_lbl))) - 1]
    if dimension == "year":
        return str(int(raw_lbl))
    if dimension == "esg_pillar":
        return ESG_PILLAR_LABELS.get(str(raw_lbl), str(raw_lbl))
    if dimension == "policy_clause":
        code = str(raw_lbl)
        desc = POLICY_CLAUSE_LABELS.get(code)
        return f"§{code} — {desc}" if desc else f"§{code}"
    return str(raw_lbl)


def _meeting_dim_map() -> dict[str, Any]:
    return {
        "year": VdsMeetingModel.year,
        "month": extract("month", VdsMeetingModel.meeting_date),
        "country": VdsMeetingModel.country,
        "meeting_type": VdsMeetingModel.meeting_type,
        "company_name": VdsMeetingModel.company_name,
        "voting_policy": VdsMeetingModel.voting_policy,
    }


def _fetch_meeting_stats_by_dim(session: Session, flt: VotingFilter, dimension: Dimension) -> dict[Any, dict[str, int]]:
    if dimension in ("fund_family", "fund_name"):
        col = func.coalesce(VdsFundModel.fund_family_name, "Unknown") if dimension == "fund_family" else VdsFundModel.fund_name
        extra = []
        if flt.fund_ids:
            extra.append(VdsMeetingFundModel.fund_id.in_(flt.fund_ids))
        if flt.fund_families:
            extra.append(VdsFundModel.fund_family_name.in_(flt.fund_families))
        q = (
            select(col, func.count(func.distinct(VdsMeetingFundModel.meeting_id)), func.count())
            .select_from(VdsMeetingFundModel)
            .join(VdsFundModel, VdsFundModel.fund_id == VdsMeetingFundModel.fund_id)
            .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsMeetingFundModel.meeting_id)
            .where(*_meeting_where(flt), *extra)
            .group_by(col)
        )
        return {r[0]: {"unique_meetings": int(r[1] or 0), "fund_meetings": int(r[2] or 0)} for r in session.execute(q).all()}

    dim_col = _meeting_dim_map().get(dimension)
    if dim_col is None:
        return {}
    q = (
        select(
            dim_col,
            func.count(VdsMeetingModel.meeting_id),
            func.coalesce(func.sum(VdsMeetingModel.fund_count), 0),
        )
        .where(*_meeting_where(flt), dim_col.is_not(None))
        .group_by(dim_col)
    )
    return {r[0]: {"unique_meetings": int(r[1] or 0), "fund_meetings": int(r[2] or 0)} for r in session.execute(q).all()}


def _stat_exprs(vote: Any, against: Any, rationale: Any) -> tuple[Any, Any, Any, Any]:
    """votable, dissent, FOR and with-rationale counts over the given ballot columns."""
    votable = func.coalesce(func.sum(case((_votable_sql(vote), 1), else_=0)), 0)
    dissent = func.coalesce(func.sum(case((against.is_(True), 1), else_=0)), 0)
    for_c = func.coalesce(func.sum(case((func.lower(vote) == "for", 1), else_=0)), 0)
    rat = func.coalesce(func.sum(case((rationale.is_not(None), 1), else_=0)), 0)
    return votable, dissent, for_c, rat


def _fetch_ballot_stats_by_dim(session: Session, flt: VotingFilter, dimension: Dimension) -> dict[Any, dict[str, int | float]]:
    B = VdsBallotItemModel
    if dimension in ("fund_family", "fund_name"):
        col = func.coalesce(VdsFundModel.fund_family_name, "Unknown") if dimension == "fund_family" else VdsFundModel.fund_name
        extra = []
        if flt.fund_ids:
            extra.append(VdsMeetingFundModel.fund_id.in_(flt.fund_ids))
        if flt.fund_families:
            extra.append(VdsFundModel.fund_family_name.in_(flt.fund_families))
        # A meeting with two funds of one family would repeat each ballot line: count every line once per label.
        lines = (
            select(col.label("dim"), B.id.label("id"), B.meeting_id.label("mid"), B.house_vote.label("vote"),
                   B.voted_against_mgmt.label("against"), B.rationale.label("rat"))
            .select_from(B)
            .join(VdsMeetingModel, VdsMeetingModel.meeting_id == B.meeting_id)
            .join(VdsMeetingFundModel, VdsMeetingFundModel.meeting_id == B.meeting_id)
            .join(VdsFundModel, VdsFundModel.fund_id == VdsMeetingFundModel.fund_id)
            .where(*_ballot_where(flt), *extra)
            .distinct()
            .subquery()
        )
        votable_c, dissent_c, for_c, rat_c = _stat_exprs(lines.c.vote, lines.c.against, lines.c.rat)
        q = (
            select(lines.c.dim, func.count(lines.c.id), votable_c, dissent_c, rat_c, func.count(func.distinct(lines.c.mid)), for_c)
            .group_by(lines.c.dim)
        )
    else:
        dim_map = {
            **_meeting_dim_map(),
            "year": B.year,
            "esg_pillar": B.esg_pillar,
            "sponsor": B.sponsor,
            "proposal_category": B.proposal_category,
            "house_vote": B.house_vote,
            "policy_clause": B.policy_clause,
        }
        dim_col = dim_map[dimension]
        votable_c, dissent_c, for_c, rat_c = _stat_exprs(B.house_vote, B.voted_against_mgmt, B.rationale)
        q = (
            select(dim_col, func.count(B.id), votable_c, dissent_c, rat_c, func.count(func.distinct(B.meeting_id)), for_c)
            .select_from(B)
            .join(VdsMeetingModel, VdsMeetingModel.meeting_id == B.meeting_id)
            .where(*_ballot_where(flt), dim_col.is_not(None))
            .group_by(dim_col)
        )
    out: dict[Any, dict[str, int | float]] = {}
    for r in session.execute(q).all():
        tot, vot, dis, rat, mtgs, fcnt = int(r[1] or 0), int(r[2] or 0), int(r[3] or 0), int(r[4] or 0), int(r[5] or 0), int(r[6] or 0)
        out[r[0]] = {
            "proposals": tot,
            "votable_proposals": vot,
            "for_rate": round((fcnt / vot) * 100.0, 1) if vot else 0.0,
            "dissent_count": dis,
            "dissent_rate": round((dis / vot) * 100.0, 1) if vot else 0.0,
            "with_rationale": rat,
            "ballot_meetings": mtgs,
        }
    return out


def query_widget(
    session: Session,
    flt: VotingFilter,
    *,
    dimension: Dimension,
    metric: Metric,
    metrics: list[Metric] | None = None,
    limit: int = 12,
    sort_dir: Literal["desc", "asc"] = "desc",
) -> dict[str, Any]:
    """Run a multi-column aggregation query for any (dimension, metrics) widget configuration."""
    capped = max(1, min(limit, 50))
    req_metrics: list[Metric] = list(dict.fromkeys(metrics or [metric]))
    primary: Metric = metric if metric in req_metrics else req_metrics[0]

    ballot_only_dims = ("house_vote", "policy_clause", "esg_pillar", "sponsor", "proposal_category")
    needs_ballots = dimension in ballot_only_dims or any(
        m in ("proposals", "votable_proposals", "for_rate", "dissent_count", "dissent_rate", "with_rationale") for m in req_metrics
    )
    m_stats = _fetch_meeting_stats_by_dim(session, flt, dimension)
    b_stats = _fetch_ballot_stats_by_dim(session, flt, dimension) if needs_ballots else {}

    keys = list(b_stats.keys()) if dimension in ballot_only_dims else list(dict.fromkeys([*m_stats.keys(), *b_stats.keys()]))
    combined: list[tuple[Any, dict[str, int | float]]] = []
    for k in keys:
        ms = m_stats.get(k, {})
        bs = b_stats.get(k, {})
        vals: dict[str, int | float] = {
            "unique_meetings": int(ms.get("unique_meetings", bs.get("ballot_meetings", 0))),
            "fund_meetings": int(ms.get("fund_meetings", 0)),
            "proposals": int(bs.get("proposals", 0)),
            "votable_proposals": int(bs.get("votable_proposals", 0)),
            "for_rate": float(bs.get("for_rate", 0.0)),
            "dissent_count": int(bs.get("dissent_count", 0)),
            "dissent_rate": float(bs.get("dissent_rate", 0.0)),
            "with_rationale": int(bs.get("with_rationale", 0)),
        }
        if primary in ("dissent_rate", "for_rate") and vals["votable_proposals"] < 5:
            continue
        combined.append((k, vals))

    base_total = sum(float(v.get(primary, 0)) for _, v in combined) or 1.0  # over every row, before the top-N cut
    if dimension in ("year", "month"):
        combined.sort(key=lambda pair: int(pair[0]))
    else:
        combined.sort(key=lambda pair: float(pair[1].get(primary, 0)), reverse=(sort_dir == "desc"))
        combined = combined[:capped]

    points = []
    for k, vals in combined:
        pval = vals.get(primary, 0)
        # A rate is its own share; dividing a rate by the sum of rates means nothing.
        share = float(pval) if primary in ("dissent_rate", "for_rate") else round(float(pval) / base_total * 100.0, 1)
        vals["share_pct"] = share
        row_values = {m: vals.get(m, 0) for m in req_metrics}
        points.append({
            "label": _format_label(dimension, k),
            "value": pval,
            "secondary": int(vals.get("fund_meetings") or vals.get("dissent_count") or 0),
            "share_pct": share,
            "values": row_values,
        })

    return {
        "dimension": dimension,
        "metric": primary,
        "metrics": req_metrics,
        "columns": [{"key": m, "label": METRIC_LABELS.get(m, m)} for m in req_metrics],
        "total": int(base_total),
        "points": points,
    }


def query_proposals(
    session: Session,
    flt: VotingFilter,
    *,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Return paginated proposal-level vote records with rationales."""
    conds = _ballot_where(flt)
    total = int(
        session.scalar(
            select(func.count(VdsBallotItemModel.id))
            .select_from(VdsBallotItemModel)
            .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
            .where(*conds)
        )
        or 0
    )
    q = (
        select(VdsBallotItemModel, VdsMeetingModel)
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
        .where(*conds)
        .order_by(VdsMeetingModel.meeting_date.desc(), VdsMeetingModel.company_name.asc(), VdsBallotItemModel.id.asc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 500)))
    )
    items = [
        {
            "id": int(b.id),
            "year": int(b.year),
            "meeting_id": int(b.meeting_id),
            "company_name": m.company_name,
            "ticker": m.ticker or "",
            "country": m.country or "",
            "meeting_date": m.meeting_date.isoformat() if m.meeting_date else "",
            "meeting_type": m.meeting_type or "",
            "item_number": b.item_number or "",
            "proposal_text": b.proposal_text,
            "mgmt_rec": b.mgmt_rec or "",
            "house_vote": b.house_vote or "",
            "voted_against_mgmt": bool(b.voted_against_mgmt),
            "esg_pillar": b.esg_pillar or "G",
            "sponsor": b.sponsor or "Management",
            "proposal_category": b.proposal_category or "Other / Routine",
            "policy_clause": b.policy_clause or "",
            "rationale": b.rationale or "",
        }
        for b, m in session.execute(q).all()
    ]
    return {"total": total, "items": items}


def _agenda_topic_key(proposal_category: str, proposal_text: str) -> str:
    cat = (proposal_category or "Other / Routine").strip()
    low = (proposal_text or "").lower()
    if cat in ("Say on Pay / Remuneration", "Climate Transition Plan (Mgmt)", "Audit & Auditors", "Board & Mgmt Discharge"):
        return cat
    if "preemptive" in low or "pre-emptive" in low or "authorized capital" in low or "issue of equity" in low:
        return "Non-Preemptive Capital Authority"
    if "independent" in low and "chair" in low:
        return "Independent Board Chair"
    if "repurchase" in low or "buyback" in low:
        return "Share Repurchase Authority"
    return cat


def _summarize_meeting_ballots(items: list[VdsBallotItemModel]) -> dict[str, Any]:
    for_c = against_c = abstain_c = withhold_c = dissent_c = votable = 0
    esg = {"E": 0, "S": 0, "G": 0}
    clauses: list[str] = []
    cats: list[str] = []
    dissents: list[dict[str, Any]] = []
    agenda: list[dict[str, Any]] = []
    for b in items:
        v = (b.house_vote or "").strip().lower()
        if v == "for":
            for_c += 1
        elif v == "against":
            against_c += 1
        elif v == "abstain":
            abstain_c += 1
        elif v == "withhold":
            withhold_c += 1
        if _is_votable(v):
            votable += 1
        p = (b.esg_pillar or "G").upper()
        if p in esg:
            esg[p] += 1
        cat = b.proposal_category or "Other / Routine"
        if cat not in cats:
            cats.append(cat)
        entry = {
            "item_number": b.item_number or "",
            "proposal_text": b.proposal_text,
            "house_vote": b.house_vote or "",
            "mgmt_rec": b.mgmt_rec or "",
            "voted_against_mgmt": bool(b.voted_against_mgmt),
            "esg_pillar": p,
            "sponsor": b.sponsor or "Management",
            "proposal_category": cat,
            "topic_key": _agenda_topic_key(cat, b.proposal_text),
            "policy_clause": b.policy_clause or "",
            "rationale": b.rationale or "",
            "repeat_item_years": [],
            "repeat_reason_years": [],
        }
        agenda.append(entry)
        if b.voted_against_mgmt:
            dissent_c += 1
            if b.policy_clause and b.policy_clause not in clauses:
                clauses.append(b.policy_clause)
            if len(dissents) < 8:
                dissents.append(entry)
    denom = max(votable, 1)
    return {
        "proposals_total": len(items),
        "votable_proposals": votable,
        "for_count": for_c,
        "against_count": against_c,
        "abstain_count": abstain_c,
        "withhold_count": withhold_c,
        "dissent_count": dissent_c,
        "for_rate_pct": round((for_c / denom) * 100.0, 1) if votable else 0.0,
        "dissent_rate_pct": round((dissent_c / denom) * 100.0, 1) if votable else 0.0,
        "esg_counts": esg,
        "key_clauses": clauses[:5],
        "key_categories": cats[:5],
        "top_dissents": dissents,
        "agenda": agenda,
    }


def _tag_recurring_dissents(events: list[dict[str, Any]]) -> None:
    """Tag each agenda item with the years we voted against the same agenda topic or same policy clause."""
    topic_years: dict[str, set[int]] = {}
    reason_years: dict[tuple[str, str], set[int]] = {}
    clause_years: dict[str, set[int]] = {}
    for ev in events:
        yr = int(ev["year"])
        for item in ev["agenda"]:
            if not item["voted_against_mgmt"]:
                continue
            tk = item["topic_key"]
            topic_years.setdefault(tk, set()).add(yr)
            cl = item["policy_clause"]
            if cl:
                clause_years.setdefault(cl, set()).add(yr)
                reason_years.setdefault((tk, cl), set()).add(yr)

    for ev in events:
        for item in ev["agenda"]:
            if not item["voted_against_mgmt"]:
                continue
            t_yrs = sorted(topic_years.get(item["topic_key"], set()))
            item["repeat_item_years"] = t_yrs if len(t_yrs) >= 2 else []
            cl = item["policy_clause"]
            if cl:
                r_yrs = sorted(reason_years.get((item["topic_key"], cl), set()))
                c_yrs = sorted(clause_years.get(cl, set()))
                best = r_yrs if len(r_yrs) >= 2 else (c_yrs if len(c_yrs) >= 2 else [])
                item["repeat_reason_years"] = best


def _lookup_company_profile(
    session: Session, company_name: str, country: str, ticker: str,
) -> dict[str, Any]:
    """Pull central company metadata (sector, country, GICS, business model, market cap, segments)."""
    resolved_country = country or ""
    resolved_sector = ""
    resolved_ticker = ticker or ""
    gics_code = ""
    try:
        cm = session.scalar(
            select(CompanyModel).where(func.lower(CompanyModel.name) == company_name.lower()).limit(1)
        )
        if cm is None and ticker:
            cm = session.scalar(
                select(CompanyModel).where(func.lower(CompanyModel.ticker) == ticker.lower()).limit(1)
            )
        if cm is not None:
            resolved_country = cm.country or resolved_country
            resolved_sector = cm.sector or resolved_sector
            resolved_ticker = cm.ticker or resolved_ticker
            gics_code = cm.gics_code or ""
    except OperationalError:
        pass
    if not resolved_sector:
        try:
            sm = session.scalar(
                select(StwCompanyModel).where(func.lower(StwCompanyModel.name) == company_name.lower()).limit(1)
            )
            if sm is not None and sm.sector:
                resolved_sector = sm.sector
        except OperationalError:
            pass
    return {
        "company_name": company_name,
        "ticker": resolved_ticker,
        "country": resolved_country,
        "region": classify_region(resolved_country),
        "sector": resolved_sector or classify_sector(company_name),
        "gics_code": gics_code,
        "market_cap": "",
        "business_model": "",
        "segments": [],
    }


def _query_company_equity_holdings(
    session: Session, mids: list[int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """List legal entities and individual funds holding equity positions (voted ballots) in the company."""
    rows = session.execute(
        select(
            VdsFundModel.fund_id,
            VdsFundModel.fund_name,
            VdsFundModel.fund_family_name,
            func.count(func.distinct(VdsMeetingFundModel.meeting_id)),
            func.max(VdsMeetingModel.meeting_date),
        )
        .join(VdsMeetingFundModel, VdsMeetingFundModel.fund_id == VdsFundModel.fund_id)
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsMeetingFundModel.meeting_id)
        .where(VdsMeetingFundModel.meeting_id.in_(mids))
        .group_by(VdsFundModel.fund_id, VdsFundModel.fund_name, VdsFundModel.fund_family_name)
        .order_by(func.count(func.distinct(VdsMeetingFundModel.meeting_id)).desc(), VdsFundModel.fund_name.asc())
    ).all()

    fund_holdings: list[dict[str, Any]] = []
    entity_map: dict[str, dict[str, Any]] = {}
    for fid, fname, ffamily, m_cnt, latest_dt in rows:
        le = ffamily or "Unassigned entity"
        fund_holdings.append({
            "fund_id": int(fid),
            "fund_name": str(fname),
            "legal_entity": le,
            "meetings_voted": int(m_cnt or 0),
            "latest_meeting_date": latest_dt.isoformat() if latest_dt else "",
        })
        bucket = entity_map.setdefault(le, {"legal_entity": le, "fund_count": 0, "meetings_voted": 0})
        bucket["fund_count"] += 1
        bucket["meetings_voted"] = max(bucket["meetings_voted"], int(m_cnt or 0))

    legal_entity_holdings = sorted(entity_map.values(), key=lambda x: (-x["fund_count"], x["legal_entity"]))
    return legal_entity_holdings, fund_holdings


def query_company_timeline(session: Session, flt: VotingFilter, *, limit: int = 24) -> dict[str, Any]:
    """Return chronological multi-year shareholder meeting voting timeline with profile, holdings & recurring dissent tags."""
    m_conds = _meeting_where(flt)
    meetings = list(
        session.scalars(
            select(VdsMeetingModel)
            .where(*m_conds)
            .order_by(VdsMeetingModel.meeting_date.asc(), VdsMeetingModel.meeting_id.asc())
            .limit(max(1, min(limit, 60)))
        )
    )
    if not meetings:
        return {
            "company_name": flt.companies[0] if flt.companies else "",
            "company_profile": None,
            "legal_entity_holdings": [],
            "fund_holdings": [],
            "persistence_status": "None",
            "persistent_issues": [],
            "events": [],
        }

    mids = [int(m.meeting_id) for m in meetings]
    fund_counts = {
        int(mid): int(cnt)
        for mid, cnt in session.execute(
            select(VdsMeetingFundModel.meeting_id, func.count(VdsMeetingFundModel.fund_id))
            .where(VdsMeetingFundModel.meeting_id.in_(mids))
            .group_by(VdsMeetingFundModel.meeting_id)
        ).all()
    }
    ballots_by_mid: dict[int, list[VdsBallotItemModel]] = {mid: [] for mid in mids}
    for b in session.scalars(select(VdsBallotItemModel).where(VdsBallotItemModel.meeting_id.in_(mids)).order_by(VdsBallotItemModel.id.asc())):
        ballots_by_mid[int(b.meeting_id)].append(b)

    events: list[dict[str, Any]] = []
    for m in meetings:
        mid = int(m.meeting_id)
        summary = _summarize_meeting_ballots(ballots_by_mid.get(mid, []))
        events.append({
            "meeting_id": mid,
            "year": int(m.year),
            "meeting_date": m.meeting_date.isoformat() if m.meeting_date else str(m.year),
            "meeting_type": m.meeting_type or "Annual",
            "company_name": m.company_name,
            "country": m.country or "",
            "ticker": m.ticker or "",
            "funds_count": fund_counts.get(mid, 0),
            **summary,
        })
    _tag_recurring_dissents(events)
    co_name = flt.companies[0] if flt.companies else meetings[0].company_name
    latest_m = meetings[-1]
    profile = _lookup_company_profile(session, co_name, latest_m.country or "", latest_m.ticker or "")
    legal_entity_holdings, fund_holdings = _query_company_equity_holdings(session, mids)
    co_flt = VotingFilter(
        years=flt.years,
        companies=[co_name],
        fund_families=flt.fund_families,
        fund_ids=flt.fund_ids,
    )
    persistent_issues = query_repeat_offenders(session, co_flt, limit=20).get("items", [])
    if any(i.get("status") == "Persistent" for i in persistent_issues):
        persistence_status = "Persistent"
    elif persistent_issues:
        persistence_status = "Remediated"
    else:
        persistence_status = "None"
    return {
        "company_name": co_name,
        "company_profile": profile,
        "legal_entity_holdings": legal_entity_holdings,
        "fund_holdings": fund_holdings,
        "persistence_status": persistence_status,
        "persistent_issues": persistent_issues,
        "events": events,
    }


REGION_MAP: dict[str, str] = {
    "Germany": "Europe (ex-UK)",
    "France": "Europe (ex-UK)",
    "Italy": "Europe (ex-UK)",
    "Switzerland": "Europe (ex-UK)",
    "Netherlands": "Europe (ex-UK)",
    "Spain": "Europe (ex-UK)",
    "Sweden": "Europe (ex-UK)",
    "Finland": "Europe (ex-UK)",
    "Denmark": "Europe (ex-UK)",
    "Norway": "Europe (ex-UK)",
    "Belgium": "Europe (ex-UK)",
    "Austria": "Europe (ex-UK)",
    "Ireland": "Europe (ex-UK)",
    "Poland": "Europe (ex-UK)",
    "Portugal": "Europe (ex-UK)",
    "Luxembourg": "Europe (ex-UK)",
    "United Kingdom": "United Kingdom",
    "Jersey": "United Kingdom",
    "Guernsey": "United Kingdom",
    "USA": "North America",
    "United States": "North America",
    "Canada": "North America",
    "Bermuda": "North America",
    "Japan": "Asia-Pacific (Dev.)",
    "Australia": "Asia-Pacific (Dev.)",
    "Singapore": "Asia-Pacific (Dev.)",
    "Hong Kong": "Asia-Pacific (Dev.)",
    "New Zealand": "Asia-Pacific (Dev.)",
    "South Korea": "Asia-Pacific (Dev.)",
    "Taiwan": "Asia-Pacific (Dev.)",
}

SECTOR_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Financials", ("bank", "banc", "insur", "allianz", "axa", "unicredit", "visa", "mastercard", "capital", "financial", "reit", "legal & general", "zurich", "munich re", "jpmorgan", "goldman")),
    ("Technology", ("tech", "software", "semiconductor", "micro", "apple", "nvidia", "microsoft", "alphabet", "meta", "oracle", "sap", "asml", "cyber", "zscaler", "cloud", "data")),
    ("Healthcare", ("pharma", "health", "bio", "med", "roche", "novartis", "sanofi", "pfizer", "merck", "lilly", "novo nordisk", "astrazeneca", "therapeutics")),
    ("Energy & Utilities", ("energy", "oil", "gas", "shell", "totalenergies", "bp ", "exxon", "chevron", "power", "electric", "utilities", "rwe", "e.on", "enel", "iberdrola", "renewable")),
    ("Industrials", ("siemens", "airbus", "boeing", "industrial", "engineering", "construction", "transport", "rail", "aero", "valmet", "schneider", "abb ", "volvo", "caterpillar")),
    ("Materials & Chemicals", ("mining", "anglo american", "rio tinto", "bhp", "basf", "chemical", "steel", "cement", "holcim", "materials", "metals", "linde")),
    ("Consumer & Retail", ("foods", "tyson", "retail", "consumer", "auto", "volkswagen", "bmw", "mercedes", "toyota", "nestle", "unilever", "lvmh", "beverage", "apparel", "hotel")),
    ("Real Estate & Telecom", ("properties", "real estate", "telecom", "telekom", "vodafone", "orange", "telefonica", "media", "communications")),
)

EMERGING_TOPICS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("AI Governance & Ethical AI", "G / S", ("artificial intelligence", " ai ", "generative ai", "algorithmic", "facial recognition", "ai ethics", "ai risk")),
    ("Climate & Nature Transition Plans", "E", ("transition plan", "climate action plan", "say on climate", "biodiversity", "nature", "deforestation", "net zero")),
    ("Virtual-Only AGMs & Shareholder Rights", "G", ("virtual", "electronic meeting", "hybrid meeting", "remote participation")),
    ("Cybersecurity & Data Privacy", "G / S", ("cybersecurity", "cyber security", "data privacy", "data breach", "information security")),
    ("Scope 3 & Supply Chain Emissions", "E", ("scope 3", "value chain emissions", "methane", "fossil fuel financing", "financed emissions")),
    ("Workforce, Human Rights & Living Wage", "S", ("human rights", "living wage", "freedom of association", "pay gap", "gender pay", "worker safety", "supply chain labor")),
    ("Anti-ESG / Politicized Proposals", "G", ("anti-esg", "dei audit", "civil rights audit", "viewpoint", "debanking", "ideological")),
)


def classify_region(country: str | None) -> str:
    if not country:
        return "Emerging Markets"
    return REGION_MAP.get(country.strip(), "Emerging Markets")


def classify_sector(company_name: str | None) -> str:
    low = f" {(company_name or '').lower()} "
    for sector, kws in SECTOR_KEYWORDS:
        if any(k in low for k in kws):
            return sector
    return "Other / Diversified"


def _match_region_or_country(country: str | None, target: str) -> bool:
    if not target or target == "all_other":
        return True
    c = (country or "").strip()
    return c.lower() == target.lower() or classify_region(c).lower() == target.lower()


def _agg_rates(items: list[tuple[int, str, str, str, bool]]) -> dict[str, Any]:
    vot = for_c = dis_c = 0
    for _yr, _cat, _sec, vote, against in items:
        v = vote.lower()
        if _is_votable(v):
            vot += 1
        if v == "for":
            for_c += 1
        if against:
            dis_c += 1
    denom = max(vot, 1)
    return {
        "proposals": len(items),
        "votable": vot,
        "for_rate_pct": round((for_c / denom) * 100.0, 1) if vot else 0.0,
        "dissent_rate_pct": round((dis_c / denom) * 100.0, 1) if vot else 0.0,
    }


def _collect_emerging_topics(
    rows: list[tuple[int, str, str, str, str, bool]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for name, pillar, kws in EMERGING_TOPICS:
        by_yr: dict[int, int] = {}
        reg_cnt: dict[str, int] = {}
        for_c = vot = total = 0
        for yr, country, text, vote, _cat, _ag in rows:
            low = f" {text.lower()} "
            if not any(k in low for k in kws):
                continue
            total += 1
            by_yr[yr] = by_yr.get(yr, 0) + 1
            reg = classify_region(country)
            reg_cnt[reg] = reg_cnt.get(reg, 0) + 1
            v = vote.lower()
            if _is_votable(v):
                vot += 1
            if v == "for":
                for_c += 1
        if total == 0:
            continue
        yrs = sorted(by_yr)
        first_v = by_yr.get(yrs[0], 0)
        last_v = by_yr.get(yrs[-1], 0)
        yoy = round(((last_v - first_v) / max(first_v, 1)) * 100.0, 1) if len(yrs) >= 2 else 0.0
        top_reg = max(reg_cnt.items(), key=lambda kv: kv[1])[0] if reg_cnt else "Global"
        results.append({
            "topic": name,
            "pillar": pillar,
            "total": total,
            "for_rate_pct": round((for_c / max(vot, 1)) * 100.0, 1) if vot else 0.0,
            "growth_pct": yoy,
            "top_region": top_reg,
            "by_year": {str(k): v for k, v in sorted(by_yr.items())},
        })
    results.sort(key=lambda r: (-r["total"], r["topic"]))
    return results


def query_regional_benchmark(
    session: Session,
    flt: VotingFilter,
    *,
    focus: str = "Europe (ex-UK)",
    benchmark: str = "all_other",
    sector: str | None = None,
) -> dict[str, Any]:
    """Compare a focus region/market against a peer region/market (or rest of world) across years, categories, sectors, and emerging topics."""
    conds = _ballot_where(flt)
    rows = session.execute(
        select(
            VdsBallotItemModel.year,
            VdsMeetingModel.country,
            VdsMeetingModel.company_name,
            VdsBallotItemModel.proposal_category,
            VdsBallotItemModel.house_vote,
            VdsBallotItemModel.voted_against_mgmt,
            VdsBallotItemModel.proposal_text,
        )
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
        .where(*conds)
    ).all()

    focus_items: list[tuple[int, str, str, str, bool]] = []
    bench_items: list[tuple[int, str, str, str, bool]] = []
    topic_rows: list[tuple[int, str, str, str, str, bool]] = []

    for yr, country, comp, cat, vote, against, ptext in rows:
        sec = classify_sector(comp)
        if sector and sec.lower() != sector.lower():
            continue
        rec = (int(yr), cat or "Other / Routine", sec, vote or "", bool(against))
        in_focus = _match_region_or_country(country, focus)
        in_bench = (not in_focus) if benchmark == "all_other" else _match_region_or_country(country, benchmark)
        if in_focus:
            focus_items.append(rec)
        if in_bench:
            bench_items.append(rec)
        if in_focus or in_bench:
            topic_rows.append((int(yr), country or "", ptext or "", vote or "", cat or "", bool(against)))

    years = sorted({r[0] for r in focus_items} | {r[0] for r in bench_items})
    yearly = [
        {
            "year": y,
            "focus_dissent_pct": _agg_rates([r for r in focus_items if r[0] == y])["dissent_rate_pct"],
            "benchmark_dissent_pct": _agg_rates([r for r in bench_items if r[0] == y])["dissent_rate_pct"],
            "focus_for_pct": _agg_rates([r for r in focus_items if r[0] == y])["for_rate_pct"],
            "benchmark_for_pct": _agg_rates([r for r in bench_items if r[0] == y])["for_rate_pct"],
        }
        for y in years
    ]

    cats = sorted({r[1] for r in focus_items} | {r[1] for r in bench_items})
    by_category = []
    for c in cats:
        fa = _agg_rates([r for r in focus_items if r[1] == c])
        ba = _agg_rates([r for r in bench_items if r[1] == c])
        by_category.append({
            "label": c,
            "focus_proposals": fa["proposals"],
            "focus_dissent_pct": fa["dissent_rate_pct"],
            "benchmark_dissent_pct": ba["dissent_rate_pct"],
            "gap_pp": round(fa["dissent_rate_pct"] - ba["dissent_rate_pct"], 1),
        })
    by_category.sort(key=lambda x: -abs(x["gap_pp"]))

    secs = sorted({r[2] for r in focus_items} | {r[2] for r in bench_items})
    by_sector = []
    for s in secs:
        fa = _agg_rates([r for r in focus_items if r[2] == s])
        ba = _agg_rates([r for r in bench_items if r[2] == s])
        by_sector.append({
            "label": s,
            "focus_proposals": fa["proposals"],
            "focus_dissent_pct": fa["dissent_rate_pct"],
            "benchmark_dissent_pct": ba["dissent_rate_pct"],
            "gap_pp": round(fa["dissent_rate_pct"] - ba["dissent_rate_pct"], 1),
        })
    by_sector.sort(key=lambda x: -x["focus_proposals"])

    return {
        "focus": focus,
        "benchmark": "All Other Regions" if benchmark == "all_other" else benchmark,
        "sector": sector or "All Sectors",
        "focus_summary": _agg_rates(focus_items),
        "benchmark_summary": _agg_rates(bench_items),
        "yearly": yearly,
        "by_category": by_category[:10],
        "by_sector": by_sector[:10],
        "emerging_topics": _collect_emerging_topics(topic_rows),
    }


def query_company_peer_benchmark(
    session: Session,
    flt: VotingFilter,
    *,
    company_name: str | None = None,
    sector: str | None = None,
    region: str | None = None,
    min_votable: int = 5,
    limit: int = 10,
) -> dict[str, Any]:
    """Rank companies within a sector and/or region by votes against management (best & worst governance performers)."""
    conds = _ballot_where(flt)
    rows = session.execute(
        select(
            VdsMeetingModel.company_name,
            VdsMeetingModel.country,
            VdsMeetingModel.ticker,
            VdsBallotItemModel.meeting_id,
            VdsBallotItemModel.house_vote,
            VdsBallotItemModel.voted_against_mgmt,
            VdsBallotItemModel.policy_clause,
        )
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
        .where(*conds)
    ).all()

    agg: dict[str, dict[str, Any]] = {}
    for comp, country, ticker, mid, vote, against, clause in rows:
        if not comp:
            continue
        sec = classify_sector(comp)
        reg = classify_region(country)
        if sector and sec.lower() != sector.lower():
            continue
        if region and not _match_region_or_country(country, region):
            continue
        entry = agg.setdefault(
            comp,
            {
                "company_name": comp,
                "country": country or "",
                "ticker": ticker or "",
                "sector": sec,
                "region": reg,
                "meetings": set(),
                "votable": 0,
                "for_count": 0,
                "dissent_count": 0,
                "clauses": {},
            },
        )
        entry["meetings"].add(int(mid))
        v = (vote or "").strip().lower()
        if _is_votable(v):
            entry["votable"] += 1
        if v == "for":
            entry["for_count"] += 1
        if against:
            entry["dissent_count"] += 1
            if clause:
                entry["clauses"][clause] = entry["clauses"].get(clause, 0) + 1

    peers: list[dict[str, Any]] = []
    for e in agg.values():
        if e["votable"] < max(1, min_votable):
            continue
        dis_pct = round((e["dissent_count"] / e["votable"]) * 100.0, 1)
        for_pct = round((e["for_count"] / e["votable"]) * 100.0, 1)
        top_cl = [c for c, _ in sorted(e["clauses"].items(), key=lambda kv: -kv[1])[:3]]
        peers.append({
            "company_name": e["company_name"],
            "country": e["country"],
            "ticker": e["ticker"],
            "sector": e["sector"],
            "region": e["region"],
            "meetings": len(e["meetings"]),
            "votable_proposals": e["votable"],
            "dissent_count": e["dissent_count"],
            "dissent_rate_pct": dis_pct,
            "for_rate_pct": for_pct,
            "top_clauses": top_cl,
        })

    if not peers:
        return {
            "peer_group_label": f"{sector or 'All Sectors'} · {region or 'All Regions'}",
            "peer_count": 0,
            "peer_avg_dissent_pct": 0.0,
            "peer_median_dissent_pct": 0.0,
            "focus_company": None,
            "worst_performers": [],
            "best_performers": [],
        }

    rates = sorted(p["dissent_rate_pct"] for p in peers)
    avg_dis = round(sum(rates) / len(rates), 1)
    mid_idx = len(rates) // 2
    med_dis = rates[mid_idx] if len(rates) % 2 == 1 else round((rates[mid_idx - 1] + rates[mid_idx]) / 2.0, 1)

    # Sort worst-to-best (highest dissent_rate_pct first) to assign rank & percentile
    by_worst = sorted(peers, key=lambda p: (-p["dissent_rate_pct"], -p["dissent_count"], p["company_name"]))
    total_n = len(by_worst)
    for idx, p in enumerate(by_worst):
        p["vs_peer_pp"] = round(p["dissent_rate_pct"] - avg_dis, 1)
        p["worst_rank"] = idx + 1
        p["percentile"] = round(((idx) / max(total_n - 1, 1)) * 100.0, 1) if total_n > 1 else 50.0

    by_best = sorted(peers, key=lambda p: (p["dissent_rate_pct"], -p["votable_proposals"], p["company_name"]))
    focus = None
    if company_name:
        focus = next((p for p in by_worst if p["company_name"].lower() == company_name.lower()), None)
    if focus is None:
        focus = by_worst[0]

    cap = max(1, min(limit, 25))
    return {
        "peer_group_label": f"{sector or 'All Sectors'} · {region or 'All Regions'}",
        "peer_count": total_n,
        "peer_avg_dissent_pct": avg_dis,
        "peer_median_dissent_pct": med_dis,
        "focus_company": focus,
        "worst_performers": by_worst[:cap],
        "best_performers": by_best[:cap],
    }


def _compute_remediation_rate(
    by_co_topic: dict[tuple[str, str], dict[int, bool]],
) -> tuple[int, int, float]:
    """Compute share of prior-year dissented company×topic pairs that turned FOR in the next voted year."""
    evaluated = 0
    remediated = 0
    for yr_map in by_co_topic.values():
        yrs = sorted(yr_map.keys())
        for i in range(len(yrs) - 1):
            if yr_map[yrs[i]]:  # voted against management in year i
                evaluated += 1
                if not yr_map[yrs[i + 1]]:  # voted FOR in year i+1
                    remediated += 1
    rate = round((remediated / evaluated) * 100.0, 1) if evaluated else 0.0
    return remediated, evaluated, rate


def query_repeat_offenders(
    session: Session,
    flt: VotingFilter,
    *,
    min_years: int = 2,
    limit: int = 25,
) -> dict[str, Any]:
    """Rank issuers with 2+ years of same-guideline dissent and compute portfolio remediation rate."""
    conds = _ballot_where(flt)
    rows = session.execute(
        select(
            VdsMeetingModel.company_name,
            VdsMeetingModel.country,
            VdsMeetingModel.year,
            VdsBallotItemModel.policy_clause,
            VdsBallotItemModel.proposal_category,
            VdsBallotItemModel.voted_against_mgmt,
            VdsBallotItemModel.rationale,
        )
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
        .where(*conds)
    ).all()

    by_co_clause: dict[tuple[str, str], dict[str, Any]] = {}
    by_co_topic: dict[tuple[str, str], dict[int, bool]] = {}
    for cname, country, yr, clause, cat, against, rationale in rows:
        cname_s = str(cname or "").strip()
        if not cname_s:
            continue
        yr_i = int(yr)
        cat_s = str(cat or "Other / Routine")
        t_map = by_co_topic.setdefault((cname_s, cat_s), {})
        t_map[yr_i] = t_map.get(yr_i, False) or bool(against)

        if against and clause:
            key = (cname_s, str(clause))
            rec = by_co_clause.setdefault(
                key,
                {
                    "company_name": cname_s,
                    "country": str(country or ""),
                    "sector": classify_sector(cname_s),
                    "policy_clause": str(clause),
                    "years": set(),
                    "latest_year": yr_i,
                    "latest_rationale": "",
                },
            )
            rec["years"].add(yr_i)
            if yr_i >= rec["latest_year"] and rationale:
                rec["latest_year"] = yr_i
                rec["latest_rationale"] = str(rationale)

    remediated_cnt, evaluated_cnt, remediation_rate = _compute_remediation_rate(by_co_topic)
    # Persistent = the dissent streak reaches the latest year the company was voted on; a later meeting without it = Remediated.
    last_voted = dict(
        session.execute(
            select(VdsMeetingModel.company_name, func.max(VdsMeetingModel.year))
            .where(*_meeting_where(_without_ballot_filters(flt)))
            .group_by(VdsMeetingModel.company_name)
        ).all()
    )
    offenders: list[dict[str, Any]] = []
    for rec in by_co_clause.values():
        yrs = sorted(rec["years"])
        if len(yrs) < min_years:
            continue
        offenders.append({
            "company_name": rec["company_name"],
            "country": rec["country"],
            "sector": rec["sector"],
            "policy_clause": rec["policy_clause"],
            "streak_years": len(yrs),
            "years": yrs,
            "latest_year": yrs[-1],
            "status": "Persistent" if yrs[-1] >= int(last_voted.get(rec["company_name"], yrs[-1])) else "Remediated",
            "latest_rationale": rec["latest_rationale"],
        })
    offenders.sort(key=lambda r: (-r["streak_years"], -r["latest_year"], r["company_name"]))
    return {
        "remediated_count": remediated_cnt,
        "evaluated_transitions": evaluated_cnt,
        "remediation_rate_pct": remediation_rate,
        "total_repeat_offenders": len(offenders),
        "items": offenders[: max(1, min(limit, 100))],
    }


def query_split_votes(
    session: Session,
    flt: VotingFilter,
    *,
    limit: int = 30,
) -> dict[str, Any]:
    """Find agenda items of one meeting that carry two different real votes.

    VDS stores one vote per ballot line, not one per legal entity or fund, so a split only shows when a meeting
    lists the same item (number and text) twice with different votes. `votes_by_entity` maps each vote to its number
    of ballot lines.
    """
    rows = session.execute(
        select(
            VdsBallotItemModel.meeting_id,
            VdsMeetingModel.company_name,
            VdsMeetingModel.country,
            VdsMeetingModel.meeting_date,
            VdsBallotItemModel.item_number,
            VdsBallotItemModel.proposal_text,
            VdsBallotItemModel.house_vote,
            VdsBallotItemModel.policy_clause,
            VdsBallotItemModel.rationale,
        )
        .join(VdsMeetingModel, VdsMeetingModel.meeting_id == VdsBallotItemModel.meeting_id)
        .where(*_ballot_where(flt), VdsBallotItemModel.house_vote.is_not(None))
    ).all()

    grouped: dict[tuple[int, str, str], dict[str, Any]] = {}
    for mid, cname, country, mdate, item_no, ptext, vote, clause, rationale in rows:
        v_norm = str(vote or "").strip()
        if not _is_votable(v_norm):
            continue
        # the same number with different proposal text is two resolutions (e.g. a proxy contest's two cards)
        rec = grouped.setdefault(
            (int(mid), str(item_no or "").strip(), str(ptext or "").strip().lower()),
            {
                "company_name": str(cname or ""),
                "country": str(country or ""),
                "meeting_date": mdate.isoformat() if mdate else "",
                "item_number": str(item_no or ""),
                "proposal_text": str(ptext or ""),
                "policy_clause": str(clause or ""),
                "rationale": str(rationale or ""),
                "votes_by_entity": {},
            },
        )
        votes = rec["votes_by_entity"]
        votes[v_norm] = votes.get(v_norm, 0) + 1

    total_checked = len(grouped)
    splits: list[dict[str, Any]] = []
    for rec in grouped.values():
        if len({v.lower() for v in rec["votes_by_entity"]}) >= 2:
            splits.append({**rec, "votes_by_entity": {v: f"{n} ballot line(s)" for v, n in rec["votes_by_entity"].items()}})
    splits.sort(key=lambda r: (r["meeting_date"], r["company_name"]), reverse=True)
    alignment_pct = round(((total_checked - len(splits)) / total_checked) * 100.0, 2) if total_checked else 100.0
    return {
        "total_resolutions_checked": total_checked,
        "split_count": len(splits),
        "alignment_pct": alignment_pct,
        "items": splits[: max(1, min(limit, 100))],
    }
