"""ISS VDS Postgres ingest & non-VDS vote purge (spec stewardiq-voting-studio).

Loads downloaded VDS JSON/JSONL files (`funds.json`, `meetings_{year}.json`, `ballots_{year}.jsonl`)
idempotently into `vds_funds`, `vds_meetings`, `vds_meeting_funds`, and `vds_ballot_items`, and provides
`purge_non_vds_vote_rows` to remove all legacy non-VDS voting rows from Postgres in FK-safe order.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    VdsBallotItemModel,
    VdsFundModel,
    VdsMeetingFundModel,
    VdsMeetingModel,
    VoteDecisionModel,
    VoteDocumentModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingFreezeModel,
    VoteMeetingModel,
    VoteNpxRowModel,
    VoteProviderRecommendationModel,
    VoteRecommendationEventModel,
    VoteRecommendationModel,
    VoteShadowDisagreementModel,
)

CLAUSE_RE = re.compile(r"\b(\d+\.\d+(?:\.\d+)?)\b")

_ENV_RE = re.compile(
    r"\b(climate|ghg|greenhouse|carbon|net[- ]zero|emissions?|fossil|coal|deforestation|"
    r"biodiversity|water\s+(?:risk|usage|stewardship)|plastic|packaging|methane|renewable|"
    r"environmental|paris[- ]align|say on climate|energy transition|pollution|sustainability report)\b",
    re.IGNORECASE,
)
_SOC_RE = re.compile(
    r"\b(human rights|labou?r|worker|freedom of association|collective bargaining|"
    r"gender pay|pay gap|racial equity|diversity|inclusion|dei\b|workplace safety|"
    r"health and safety|living wage|forced labou?r|child labou?r|supply chain|"
    r"data privacy|cybersecurity|ai ethics|lobbying|political contribution|charitable|"
    r"community|public health|harassment|employee|social)\b",
    re.IGNORECASE,
)


def classify_esg_pillar(proposal_text: str | None, rationale: str | None = None, explicit: str | None = None) -> str:
    """Deterministically classify a proxy resolution into E (Environmental), S (Social), or G (Governance)."""
    if explicit:
        up = explicit.strip().upper()[:1]
        if up in ("E", "S", "G"):
            return up
    text = f"{proposal_text or ''} {rationale or ''}"
    if _ENV_RE.search(text):
        return "E"
    if _SOC_RE.search(text):
        return "S"
    return "G"


_CLIMATE_MGMT_RE = re.compile(
    r"\b(say on climate|climate\s+(?:transition|action|strategy|report|plan|progress)|"
    r"transition\s+plan|decarboni[sz]ation\s+plan|net[- ]zero\s+transition|"
    r"sustainability\s+report|approve.*climate|advisory.*climate)\b",
    re.IGNORECASE,
)
_SAY_ON_PAY_RE = re.compile(
    r"\b(remuneration|compensation|say[- ]on[- ]pay|named executive officers|"
    r"frequency of.*executive|bonus|incentive plan|equity plan|stock option|"
    r"ltip|omnibus.*plan|director.*fees|board.*remuneration)\b",
    re.IGNORECASE,
)
_DISCHARGE_RE = re.compile(r"\b(discharge|ratify acts of)\b", re.IGNORECASE)
_DIRECTOR_RE = re.compile(r"\b(elect|reelect|re-elect|appoint.*director|supervisory board|board of directors|nominee)\b", re.IGNORECASE)
_AUDIT_RE = re.compile(r"\b(auditor|audit firm|statutory audit|accounting firm)\b", re.IGNORECASE)
_CAPITAL_RE = re.compile(r"\b(dividend|allocation of income|financial statements|repurchase|buyback|share issuance|authorized capital|capital increase|preemptive)\b", re.IGNORECASE)
_MA_STRUCT_RE = re.compile(r"\b(merger|acquisition|amalgamation|articles of association|bylaws|charter|amend.*articles|spin[- ]off)\b", re.IGNORECASE)
_SH_TEXT_RE = re.compile(
    r"\b(shareholder proposal|report on|adopt.*policy|commission.*assessment|third[- ]party.*audit|"
    r"independent board chair|special meeting|written consent|simple majority|lobbying|"
    r"political contributions?|racial equity|gender pay gap|freedom of association|"
    r"ghg emissions|scope 3|fossil fuel|plastic packaging|deforestation|human rights)\b",
    re.IGNORECASE,
)
_ES_SH_RE = re.compile(
    r"\b(climate|ghg|carbon|emission|fossil|net[- ]zero|environment|human rights|diversity|pay gap|lobbying|political|worker|labou?r|social)\b",
    re.IGNORECASE,
)


def classify_sponsor_and_category(
    proposal_text: str | None,
    mgmt_rec: str | None = None,
    rationale: str | None = None,
) -> tuple[str, str]:
    """Identify Sponsor (Management vs Shareholder) and Proposal Category (Climate Transition Plan, Say on Pay, etc.)."""
    p = proposal_text or ""
    p_low = p.lower()
    m = (mgmt_rec or "").strip().lower()
    r = (rationale or "").lower()
    is_sh = (
        m == "against"
        or "shareholder proposal" in r
        or "shareholder proposal" in p_low
        or (
            m in ("", "none", "abstain")
            and bool(_SH_TEXT_RE.search(p))
            and not p_low.startswith(("approve ", "accept ", "elect ", "reelect ", "ratify ", "authorize "))
        )
    )
    sponsor = "Shareholder" if is_sh else "Management"
    if not is_sh and _CLIMATE_MGMT_RE.search(p):
        return sponsor, "Climate Transition Plan (Mgmt)"
    if is_sh:
        return sponsor, ("E&S Shareholder Proposal" if (_CLIMATE_MGMT_RE.search(p) or _ES_SH_RE.search(p)) else "Governance Shareholder Proposal")
    for regex, label in (
        (_SAY_ON_PAY_RE, "Say on Pay / Remuneration"),
        (_DISCHARGE_RE, "Board & Mgmt Discharge"),
        (_DIRECTOR_RE, "Director Elections"),
        (_AUDIT_RE, "Audit & Auditors"),
        (_CAPITAL_RE, "Capital, Dividends & Financials"),
        (_MA_STRUCT_RE, "M&A & Governance Structure"),
    ):
        if regex.search(p):
            return sponsor, label
    return sponsor, "Other / Routine"

# FK-safe deletion order for legacy non-VDS vote tables.
_LEGACY_VOTE_MODELS = (
    VoteRecommendationEventModel,
    VoteRecommendationModel,
    VoteShadowDisagreementModel,
    VoteNpxRowModel,
    VoteProviderRecommendationModel,
    VoteMeetingFreezeModel,
    VoteGovernanceFactModel,
    VoteDocumentModel,
    VoteDecisionModel,
    VoteItemModel,
    VoteMeetingModel,
)


def extract_policy_clause(rationale: str | None) -> str | None:
    """Extract the leading policy clause number (e.g. '1.1.11', '3.2.8') from ResearchNotes."""
    if not rationale:
        return None
    m = CLAUSE_RE.search(rationale)
    return m.group(1) if m else None


def _parse_date(raw: Any) -> date | None:
    if not raw:
        return None
    text = str(raw).strip()[:10]
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def count_non_vds_vote_rows(session: Session) -> dict[str, int]:
    """How many rows `purge_non_vds_vote_rows` would delete, per table."""
    return {m.__tablename__: int(session.scalar(select(func.count()).select_from(m)) or 0) for m in _LEGACY_VOTE_MODELS}


def purge_non_vds_vote_rows(session: Session) -> dict[str, int]:
    """Delete all non-VDS rows from legacy Postgres voting tables in FK-safe order."""
    deleted: dict[str, int] = {}
    for model in _LEGACY_VOTE_MODELS:
        res = session.execute(delete(model))
        deleted[model.__tablename__] = int(res.rowcount or 0)
    return deleted


def _upsert_funds(session: Session, funds_path: Path, customer_id: int) -> int:
    if not funds_path.exists():
        return 0
    rows = json.loads(funds_path.read_text(encoding="utf-8")).get("data", [])
    session.execute(delete(VdsFundModel).where(VdsFundModel.customer_id == customer_id))
    objs = [
        VdsFundModel(
            fund_id=int(r["fundID"]),
            fund_name=str(r.get("fundName") or "").strip(),
            fund_family_id=int(r["FundFamilyID"]) if r.get("FundFamilyID") is not None else None,
            fund_family_name=str(r.get("FundFamilyName") or "").strip() or None,
            customer_id=customer_id,
        )
        for r in rows
        if r.get("fundID") is not None
    ]
    session.bulk_save_objects(objs)
    return len(objs)


def _clear_year(session: Session, year: int, customer_id: int, *, links: bool, ballots: bool) -> None:
    """Delete this customer's meeting-fund links and ballot items of `year`; another customer's rows stay."""
    own = select(VdsMeetingModel.meeting_id).where(VdsMeetingModel.year == year, VdsMeetingModel.customer_id == customer_id)
    if links:
        session.execute(delete(VdsMeetingFundModel).where(VdsMeetingFundModel.year == year, VdsMeetingFundModel.meeting_id.in_(own)))
    if ballots:
        session.execute(delete(VdsBallotItemModel).where(VdsBallotItemModel.year == year, VdsBallotItemModel.meeting_id.in_(own)))


def _ingest_year_meetings(session: Session, year: int, path: Path, customer_id: int) -> tuple[int, int]:
    rows = json.loads(path.read_text(encoding="utf-8")).get("data", [])
    by_mid: dict[int, dict[str, Any]] = {}
    pairs: set[tuple[int, int]] = set()
    fund_counts: dict[int, int] = {}

    for r in rows:
        mid = int(r["meetingid"])
        fid = int(r["FundID"])
        pairs.add((mid, fid))
        by_mid.setdefault(mid, r)
    for mid, _fid in pairs:
        fund_counts[mid] = fund_counts.get(mid, 0) + 1

    clash = session.scalars(
        select(VdsMeetingModel.meeting_id).where(
            VdsMeetingModel.meeting_id.in_(by_mid), (VdsMeetingModel.year != year) | (VdsMeetingModel.customer_id != customer_id)
        )
    ).all()
    if clash:
        raise ValueError(f"meeting ids already loaded for another year or customer: {sorted(clash)[:10]}")
    session.execute(delete(VdsMeetingModel).where(VdsMeetingModel.year == year, VdsMeetingModel.customer_id == customer_id))

    meetings = [
        VdsMeetingModel(
            meeting_id=mid,
            year=year,
            company_name=str(r.get("companyname") or "").strip(),
            ticker=str(r.get("Ticker") or "").strip() or None,
            security_id=str(r.get("SecurityID") or "").strip() or None,
            country=str(r.get("Country") or "").strip() or None,
            sector=None,
            meeting_date=_parse_date(r.get("MeetingDate")),
            record_date=_parse_date(r.get("RecordDate")),
            meeting_type=str(r.get("MeetingType") or "").strip() or None,
            voting_policy=str(r.get("VotingPolicy") or "").strip() or None,
            fund_count=fund_counts[mid],
            customer_id=customer_id,
        )
        for mid, r in by_mid.items()
    ]
    session.bulk_save_objects(meetings)
    session.bulk_save_objects([VdsMeetingFundModel(meeting_id=m, fund_id=f, year=year) for m, f in pairs])
    return len(meetings), len(pairs)


def _ingest_year_ballots(session: Session, year: int, path: Path) -> int:
    """Insert the year's ballot items. `_ingest_year_meetings` already deleted this customer's old ones."""
    batch: list[VdsBallotItemModel] = []
    total = voted = 0
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            rec = json.loads(text)
            mid = int(rec["meeting_id"])
            for p in rec.get("proposals", []):
                rat = str(p.get("rationale") or "").strip() or None
                prop_text = str(p.get("proposal_text") or "").strip()
                mgmt_rec = str(p.get("mgmt_rec") or "").strip() or None
                sponsor, category = classify_sponsor_and_category(prop_text, mgmt_rec, rat)
                batch.append(
                    VdsBallotItemModel(
                        meeting_id=mid,
                        year=year,
                        item_number=str(p.get("item_number") or "").strip() or None,
                        proposal_text=prop_text,
                        mgmt_rec=mgmt_rec,
                        house_vote=str(p.get("house_vote") or "").strip() or None,
                        voted_against_mgmt=bool(p.get("voted_against_mgmt")),
                        esg_pillar=classify_esg_pillar(prop_text, rat, p.get("esg_pillar")),
                        sponsor=sponsor,
                        proposal_category=category,
                        policy_clause=extract_policy_clause(rat),
                        rationale=rat,
                    )
                )
                voted += bool(batch[-1].house_vote)
                if len(batch) >= 2000:
                    session.bulk_save_objects(batch)
                    total += len(batch)
                    batch.clear()
    if batch:
        session.bulk_save_objects(batch)
        total += len(batch)
    if total and not voted:
        raise ValueError(f"{path.name}: no proposal has a `house_vote` value; the ballots file needs that key per proposal")
    return total


def ingest_vds_directory(
    session: Session,
    data_dir: Path,
    *,
    years: list[int] | None = None,
    customer_id: int,
    purge_legacy: bool = False,
) -> dict[str, Any]:
    """Load VDS files from `data_dir` into Postgres. `purge_legacy=True` also deletes every row of the legacy
    `vote_*` tables (recommendations, approvals, audit events, N-PX rows): only on request, count it first
    with `count_non_vds_vote_rows`."""
    summary: dict[str, Any] = {
        "purged_legacy_tables": purge_non_vds_vote_rows(session) if purge_legacy else {},
        "funds": _upsert_funds(session, data_dir / "funds.json", customer_id),
        "meetings_by_year": {},
        "meeting_funds_by_year": {},
        "ballot_items_by_year": {},
    }
    target_years = years or [2023, 2024, 2025, 2026]
    for yr in target_years:
        m_path = data_dir / f"meetings_{yr}.json"
        b_path = data_dir / f"ballots_{yr}.jsonl"
        _clear_year(session, yr, customer_id, links=m_path.exists(), ballots=b_path.exists())
        if m_path.exists():
            mc, fc = _ingest_year_meetings(session, yr, m_path, customer_id)
            summary["meetings_by_year"][yr] = mc
            summary["meeting_funds_by_year"][yr] = fc
        if b_path.exists():
            summary["ballot_items_by_year"][yr] = _ingest_year_ballots(session, yr, b_path)
    return summary
