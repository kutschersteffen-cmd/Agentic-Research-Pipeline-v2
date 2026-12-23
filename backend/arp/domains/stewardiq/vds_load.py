"""Load ISS VDS files (`meetings_<year>.json`, `ballots_<year>.jsonl`) into the one voting store `vote_*`, with
`source = 'vds'` (spec one-voting-store, slice 1).

Idempotent: a row is found by `(source, external_id)`, created when new, updated when a stored field differs, and never
deleted. A meeting file has one row per fund; the first row of a `meetingid` gives the meeting, every row gives a fund
link (`vote_meeting_funds`); `funds.json` names the funds and their legal entities (`vote_funds`, voting-dashboards slice B).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteDecisionModel, VoteFundModel, VoteItemModel, VoteMeetingFundModel, VoteMeetingModel
from arp.schemas.common import new_id
from arp.schemas.vote_ledger import VoteValue
from arp.stewardship.npx_load import _VOTE, registry_company

SOURCE = "vds"


def default_years() -> tuple[int, ...]:
    """The years the loader reads when none are named: 2023 up to the current year (the files of a new year load from 1 January)."""
    return tuple(range(2023, date.today().year + 1))


DEFAULT_YEARS = default_years()

COUNTRY_CODES = {
    "Germany": "DE", "France": "FR", "Italy": "IT", "Switzerland": "CH", "Netherlands": "NL", "Spain": "ES",
    "Sweden": "SE", "Finland": "FI", "Denmark": "DK", "Norway": "NO", "Belgium": "BE", "Austria": "AT",
    "Ireland": "IE", "Poland": "PL", "Portugal": "PT", "Luxembourg": "LU", "United Kingdom": "GB", "Jersey": "JE",
    "Guernsey": "GG", "USA": "US", "United States": "US", "Canada": "CA", "Bermuda": "BM", "Japan": "JP",
    "Australia": "AU", "Singapore": "SG", "Hong Kong": "HK", "New Zealand": "NZ", "South Korea": "KR", "Taiwan": "TW",
}  # fmt: skip
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")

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
_SH_TEXT_RE = re.compile(
    r"\b(shareholder proposal|report on|adopt.*policy|commission.*assessment|third[- ]party.*audit|"
    r"independent board chair|special meeting|written consent|simple majority|lobbying|"
    r"political contributions?|racial equity|gender pay gap|freedom of association|"
    r"ghg emissions|scope 3|fossil fuel|plastic packaging|deforestation|human rights)\b",
    re.IGNORECASE,
)
# Management proposals, first match wins.
_MANAGEMENT_CATEGORIES = (
    (
        re.compile(
            r"\b(say on climate|climate\s+(?:transition|action|strategy|report|plan|progress)|"
            r"transition\s+plan|decarboni[sz]ation\s+plan|net[- ]zero\s+transition|"
            r"sustainability\s+report|approve.*climate|advisory.*climate)\b",
            re.IGNORECASE,
        ),
        "ENVIRONMENT OR CLIMATE",
    ),
    (
        re.compile(
            r"\b(remuneration|compensation|say[- ]on[- ]pay|named executive officers|"
            r"frequency of.*executive|bonus|incentive plan|equity plan|stock option|"
            r"ltip|omnibus.*plan|director.*fees|board.*remuneration)\b",
            re.IGNORECASE,
        ),
        "SECTION 14A SAY-ON-PAY VOTES",
    ),
    (re.compile(r"\b(discharge|ratify acts of)\b", re.IGNORECASE), "CORPORATE GOVERNANCE"),
    (
        re.compile(r"\b(elect|reelect|re-elect|appoint.*director|supervisory board|board of directors|nominee)\b", re.IGNORECASE),
        "DIRECTOR ELECTIONS",
    ),
    (re.compile(r"\b(auditor|audit firm|statutory audit|accounting firm)\b", re.IGNORECASE), "AUDIT-RELATED"),
    (
        re.compile(
            r"\b(dividend|allocation of income|financial statements|repurchase|buyback|share issuance|"
            r"authorized capital|capital increase|preemptive)\b",
            re.IGNORECASE,
        ),
        "CAPITAL STRUCTURE",
    ),
    (
        re.compile(
            r"\b(merger|acquisition|amalgamation|articles of association|bylaws|charter|amend.*articles|spin[- ]off)\b",
            re.IGNORECASE,
        ),
        "EXTRAORDINARY TRANSACTIONS",
    ),
)


def _is_shareholder(text: str, mgmt_rec: str) -> bool:
    low = text.lower()
    return (
        mgmt_rec == "against"
        or "shareholder proposal" in low
        or (
            mgmt_rec in ("", "none", "abstain")
            and bool(_SH_TEXT_RE.search(text))
            and not low.startswith(("approve ", "accept ", "elect ", "reelect ", "ratify ", "authorize "))
        )
    )


def classify(text: str, mgmt_rec: str) -> tuple[str, str]:
    """(proponent, N-PX category) of one proposal, from its text and management's recommendation. The reason for the vote is
    left out: published reasons often mention shareholder proposals under management items."""
    if _is_shareholder(text, mgmt_rec):
        if _ENV_RE.search(text):
            return "shareholder", "ENVIRONMENT OR CLIMATE"
        return "shareholder", "OTHER SOCIAL ISSUES" if _SOC_RE.search(text) else "SHAREHOLDER RIGHTS AND DEFENSES"
    for regex, category in _MANAGEMENT_CATEGORIES:
        if regex.search(text):
            return "issuer", category
    return "issuer", "CORPORATE GOVERNANCE"


def _day(raw: Any) -> date | None:
    try:
        return date.fromisoformat(str(raw or "").strip()[:10])
    except ValueError:
        return None


def _meeting_fields(r: dict[str, Any], session: Session) -> dict[str, Any]:
    day = _day(r.get("MeetingDate"))
    security = str(r.get("SecurityID") or "").strip().upper()
    isin = security if _ISIN.fullmatch(security) else None
    cusip = security if not isin and len(security) == 9 else None
    country = str(r.get("Country") or "").strip()
    return {
        "issuer_name": str(r.get("companyname") or "").strip() or None,
        "meeting_date": datetime(day.year, day.month, day.day, tzinfo=UTC) if day else None,
        "record_date": _day(r.get("RecordDate")),
        "meeting_type": str(r.get("MeetingType") or "").strip() or None,
        "country": COUNTRY_CODES.get(country, country) or None,
        "isin": isin,
        "cusip": cusip,
        "company_uuid": registry_company(session, isin, cusip),
    }


def _read_meetings(
    data_dir: Path, years: Iterable[int], customer_id: int, session: Session
) -> tuple[dict[int, dict[str, Any]], dict[int, set[int]]]:
    """(meetings, fund ids by meeting id)."""
    meetings: dict[int, dict[str, Any]] = {}
    funds: dict[int, set[int]] = {}
    for year in years:
        path = data_dir / f"meetings_{year}.json"
        if not path.exists():
            continue
        seen: set[int] = set()
        for r in json.loads(path.read_text(encoding="utf-8")).get("data", []):
            mid = int(r["meetingid"])
            if r.get("FundID") is not None:
                funds.setdefault(mid, set()).add(int(r["FundID"]))
            if mid in seen:
                continue  # one row per fund: the first gives the meeting
            if mid in meetings:
                raise ValueError(f"meeting {mid} is in the files of two years; no data was loaded")
            seen.add(mid)
            meetings[mid] = {"external_id": f"{customer_id}:{mid}", **_meeting_fields(r, session)}
    return meetings, funds


def _read_funds(data_dir: Path, customer_id: int, linked: set[int]) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """(funds by id, ids that `funds.json` names). A linked fund that the file lacks is named `Fund <FundID>`."""
    funds: dict[str, dict[str, Any]] = {}
    path = data_dir / "funds.json"
    rows = json.loads(path.read_text(encoding="utf-8")).get("data", []) if path.exists() else []
    for r in rows:
        if r.get("fundID") is None:
            continue
        fid = int(r["fundID"])
        funds[f"{customer_id}:{fid}"] = {
            "name": str(r.get("fundName") or "").strip() or f"Fund {fid}",
            "family_id": int(r["FundFamilyID"]) if r.get("FundFamilyID") is not None else None,
            "family_name": str(r.get("FundFamilyName") or "").strip() or None,
        }
    named = set(funds)
    for fid in linked:
        funds.setdefault(f"{customer_id}:{fid}", {"name": f"Fund {fid}", "family_id": None, "family_name": None})
    return funds, named


def _upsert_funds(session: Session, funds: dict[str, dict[str, Any]], named: set[str]) -> dict[str, int]:
    """Create missing funds, update the ones `funds.json` names; a fund only linked by a meeting is never renamed."""
    stored = {r.fund_id: r for r in session.execute(select(VoteFundModel).where(VoteFundModel.source == SOURCE)).scalars()}
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    for fid, fresh in funds.items():
        row = stored.get(fid)
        if row is None:
            session.add(VoteFundModel(fund_id=fid, source=SOURCE, **fresh))
            counts["created"] += 1
        elif fid in named and any(getattr(row, k) != v for k, v in fresh.items()):
            for k, v in fresh.items():
                setattr(row, k, v)
            counts["updated"] += 1
        else:
            counts["unchanged"] += 1
    session.flush()
    return counts


def _link_funds(session: Session, links: set[tuple[str, str]], meeting_ids: set[str]) -> dict[str, int]:
    """Add the missing (meeting, fund) links; none is removed."""
    stored = set(session.execute(select(VoteMeetingFundModel.meeting_id, VoteMeetingFundModel.fund_id).where(VoteMeetingFundModel.meeting_id.in_(meeting_ids)))) if meeting_ids else set()
    new = links - stored
    if new:
        session.execute(insert(VoteMeetingFundModel), [{"meeting_id": m, "fund_id": f} for m, f in sorted(new)])
    return {"created": len(new), "updated": 0, "unchanged": len(links & stored)}


def _read_ballots(data_dir: Path, years: Iterable[int], customer_id: int, meetings: dict[int, dict[str, Any]]):
    """(items, decisions) by external id. Item n is the 1-based position among all proposals of the meeting."""
    items: dict[str, dict[str, Any]] = {}
    decisions: dict[str, dict[str, Any]] = {}
    position: dict[int, int] = {}
    for year in years:
        path = data_dir / f"ballots_{year}.jsonl"
        if not path.exists():
            continue
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        proposals = [p for rec in lines for p in rec.get("proposals", [])]
        if proposals and not any("house_vote" in p for p in proposals):
            raise ValueError(f"{path.name}: no proposal has a `house_vote` key; the ballots file needs it per proposal")
        for rec in lines:
            mid = int(rec["meeting_id"])
            if mid not in meetings:
                raise ValueError(f"{path.name}: ballot line for meeting {mid}, which no meetings file holds; no data was loaded")
            for p in rec.get("proposals", []):
                position[mid] = position.get(mid, 0) + 1
                ext = f"{customer_id}:{mid}:{position[mid]}"
                text = str(p.get("proposal_text") or "").strip()
                rec_text = str(p.get("mgmt_rec") or "").strip().lower()
                rationale = str(p.get("rationale") or "").strip() or None
                proponent, category = classify(text, rec_text)
                items[ext] = {
                    "meeting": mid,
                    "item_number": str(p.get("item_number") or "").strip() or None,
                    "description": text,
                    "categories": [category],
                    "proponent": proponent,
                    "management_recommendation": None if rec_text in ("", "none") else rec_text,
                }
                label = str(p.get("house_vote") or "").strip()
                if label and label.lower() != "none":
                    decisions[ext] = {
                        "vote": _VOTE.get(label.upper(), VoteValue.OTHER).value,
                        "vote_label": label,
                        "against_management": bool(p.get("voted_against_mgmt")),
                        "rationale": rationale,
                    }
    return items, decisions


def _upsert(session: Session, model, key: str, rows: dict[str, dict[str, Any]], id_prefix: str, keep_if_none=()) -> tuple[dict, dict[str, str]]:
    """Create, update or leave each row; returns the counts and the primary key of every row by external id."""
    pk = getattr(model, key)
    fields = {f for row in rows.values() for f in row} - {"meeting", "external_id"}
    columns = [getattr(model, f) for f in sorted(fields)]
    stored = {
        r[0]: (r[1], dict(zip(sorted(fields), r[2:], strict=True)))
        for r in session.execute(select(model.external_id, pk, *columns).where(model.source == SOURCE))
    }
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    ids: dict[str, str] = {}
    new: list[dict[str, Any]] = []
    for ext, fresh in rows.items():
        fresh = {k: v for k, v in fresh.items() if k in fields}
        if ext not in stored:
            ids[ext] = new_id(id_prefix)
            new.append({key: ids[ext], "source": SOURCE, "external_id": ext, **fresh})
            counts["created"] += 1
            continue
        ids[ext], old = stored[ext]
        changed = {k: v for k, v in fresh.items() if old[k] != v and not (v is None and k in keep_if_none)}
        if changed:
            session.execute(update(model).where(pk == ids[ext]).values(**changed))
            counts["updated"] += 1
        else:
            counts["unchanged"] += 1
    if new:
        session.execute(insert(model), new)
    return counts, ids


def load_vds(session: Session, data_dir: Path, *, years: Iterable[int] = DEFAULT_YEARS, customer_id: int) -> dict[str, Any]:
    """Load the files of `years` found in `data_dir`. Raises ValueError, and the caller rolls back, when the files
    contradict each other (see `_read_meetings`, `_read_ballots`)."""
    years = sorted(set(years))  # item positions follow the file order, so the years are read oldest first
    meetings, fund_links = _read_meetings(data_dir, years, customer_id, session)
    funds, named = _read_funds(data_dir, customer_id, {f for fs in fund_links.values() for f in fs})
    items, decisions = _read_ballots(data_dir, years, customer_id, meetings)
    meeting_counts, meeting_ids = _upsert(
        session, VoteMeetingModel, "meeting_id", {m["external_id"]: m for m in meetings.values()}, "mtg", keep_if_none=("company_uuid", "record_date")
    )
    by_meeting = {mid: meeting_ids[m["external_id"]] for mid, m in meetings.items()}
    fund_counts = _upsert_funds(session, funds, named)
    link_counts = _link_funds(session, {(by_meeting[mid], f"{customer_id}:{f}") for mid, fs in fund_links.items() for f in fs}, set(by_meeting.values()))
    item_rows = {ext: {**v, "meeting_id": by_meeting[v["meeting"]]} for ext, v in items.items()}
    item_counts, item_ids = _upsert(session, VoteItemModel, "item_id", item_rows, "vitem")
    decision_rows = {ext: {**v, "item_id": item_ids[ext]} for ext, v in decisions.items()}
    decision_counts, _ = _upsert(session, VoteDecisionModel, "decision_id", decision_rows, "vote")
    # Nothing is deleted: what the files no longer hold is only reported. Compared in Python, not with a large IN list.
    meetings_loaded, items_loaded = set(by_meeting.values()), set(item_ids.values())
    stored_items = session.execute(select(VoteItemModel.external_id, VoteItemModel.meeting_id).where(VoteItemModel.source == SOURCE))
    stored_decisions = session.execute(select(VoteDecisionModel.external_id, VoteDecisionModel.item_id).where(VoteDecisionModel.source == SOURCE))
    return {
        "meetings": meeting_counts,
        "items": item_counts,
        "decisions": decision_counts,
        "funds": fund_counts,
        "meeting_funds": link_counts,
        "stale_items": sum(1 for ext, owner in stored_items if owner in meetings_loaded and ext not in items),
        "stale_decisions": sum(1 for ext, owner in stored_decisions if owner in items_loaded and ext not in decisions),
    }
