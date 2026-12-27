"""The figures of a meeting's company (spec proxy-desk-rules-builder, slice 3): CEO pay and shareholder return from the tags of the
proxy statement's own HTML, revenue and profit from SEC company facts. Stored per meeting in `vote_figures`; the newest year's pay and
return also become facts with source `sec_tag`, which count as grounded and beat a value the model read."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import VoteGovernanceFactModel
from arp.ingestion.inline_xbrl import tagged_numbers
from arp.ingestion.xbrl import XbrlFactSource
from arp.ingestion.xbrl_revenue import annual_revenue, quarter_revenue
from arp.schemas.common import new_id

FIGURES = "vote_figures"
SOURCE = "sec_tag"
PAY, TSR, PEER = "ecd:PeoTotalCompAmt", "ecd:TotalShareholderRtnAmt", "ecd:PeerGroupTotalShareholderRtnAmt"
_OPERATING_TAGS = ["us-gaap:OperatingIncomeLoss"]
_NET_TAGS = ["us-gaap:NetIncomeLoss", "us-gaap:ProfitLoss"]
_FACTS = (("ceo_pay", "ceo_total_pay"), ("tsr", "tsr_company_value"), ("peer_tsr", "tsr_peer_value"))  # series field -> fact key


def series_of(html: str) -> list[dict]:
    """Per fiscal year the CEO pay, and the value of $100 invested in the company and in its peer group. A year with two different pay
    values has two CEOs: its pay is None. Oldest year first."""
    values: dict[int, dict[str, set[float]]] = {}
    for tag in tagged_numbers(html, (PAY, TSR, PEER)):
        if tag.year is not None:
            values.setdefault(tag.year, {}).setdefault(tag.name, set()).add(tag.value)
    one = lambda found: next(iter(found)) if len(found) == 1 else None  # noqa: E731 - two values: two CEOs, so none
    return [{"year": y, "ceo_pay": one(v.get(PAY, set())), "tsr": one(v.get(TSR, set())), "peer_tsr": one(v.get(PEER, set()))} for y, v in sorted(values.items())]


def change_pct(value: float | None, before: float | None) -> float | None:
    return None if value is None or not before else round((value / before - 1) * 100, 1)


def with_returns(series: list[dict]) -> list[dict]:
    """Each year with `tsr_pct` and `peer_tsr_pct` (value / value of the year before - 1; the first year's before is 100) and `pay_change_pct`."""
    out, before, last_pay = [], {}, None
    for row in series:
        out.append({**row, "tsr_pct": change_pct(row["tsr"], before.get("tsr", 100.0)), "peer_tsr_pct": change_pct(row["peer_tsr"], before.get("peer_tsr", 100.0)),
                    "pay_change_pct": change_pct(row["ceo_pay"], last_pay)})  # fmt: skip
        before |= {k: row[k] for k in ("tsr", "peer_tsr") if row[k] is not None}
        last_pay = row["ceo_pay"]  # a year without pay (two CEOs) leaves the next year without a change
    return out


def pay_tsr_gap_pts(figures: dict | None) -> float | None:
    """Pay growth minus shareholder return of the newest year, in points."""
    rows = with_returns(figures["series"]) if figures and figures.get("series") else []
    newest = rows[-1] if rows else None
    if not newest or newest["pay_change_pct"] is None or newest["tsr_pct"] is None:
        return None
    return round(newest["pay_change_pct"] - newest["tsr_pct"], 1)


def financials(facts_json: dict | None, fiscal_year: int | None, quarter_end: str | None) -> dict:
    """Revenue (and the year before), operating and net income of the fiscal year, and revenue of the quarter against the same quarter a
    year earlier, from the company facts; what is not found is None."""
    out: dict = {"fiscal_year": fiscal_year, "revenue": None, "revenue_before": None, "operating_income": None, "net_income": None, "quarter": None}
    if not facts_json or fiscal_year is None:
        return out
    pick = lambda tags: XbrlFactSource.fact_for_tags(facts_json, tags, fiscal_year=fiscal_year)  # noqa: E731
    found = {"revenue": annual_revenue(facts_json, fiscal_year), "revenue_before": annual_revenue(facts_json, fiscal_year - 1),
             "operating_income": pick(_OPERATING_TAGS), "net_income": pick(_NET_TAGS)}  # fmt: skip
    out |= {k: f.value for k, f in found.items() if f}
    if quarter_end and (quarter := quarter_revenue(facts_json, quarter_end)):
        out["quarter"] = {"end": quarter_end, "revenue": quarter[0], "revenue_before": quarter[1]}
    return out


def store(dsn: str, meeting_id: str, figures: dict, actor: str) -> None:
    """Keep the figures of a meeting (`series`, the financials, the document each came from) and who read them."""
    at = datetime.now(UTC).isoformat()
    JsonDocumentRepo(dsn, FIGURES).update(meeting_id, lambda doc: {**figures, "history": [*(doc or {}).get("history", []), {"action": "read", "by": actor, "at": at}]})


def get(dsn: str, meeting_id: str) -> dict | None:
    return JsonDocumentRepo(dsn, FIGURES).get(meeting_id)


def store_facts(s: Session, meeting_id: str, series: list[dict], document_id: str | None, evidence: dict[str, dict] | None = None) -> int:
    """The newest year's pay and return as facts with source `sec_tag`, replacing earlier ones; a value that is None leaves no fact.
    `evidence` (fact key -> `page` and `quote`) is what a hand-made figures file adds; a load from the SEC has none."""
    s.execute(delete(VoteGovernanceFactModel).where(VoteGovernanceFactModel.meeting_id == meeting_id, VoteGovernanceFactModel.source == SOURCE))
    if not series:
        return 0
    newest, stored = series[-1], 0
    for field, key in _FACTS:
        if newest[field] is not None:
            s.add(VoteGovernanceFactModel(fact_id=new_id("vfact"), meeting_id=meeting_id, fact_key=key, value_num=newest[field], fiscal_period=f"FY{newest['year']}",
                                          document_id=document_id, grounded=True, source=SOURCE, **(evidence or {}).get(key, {}), created_by="sec", created_at=datetime.now(UTC)))  # fmt: skip
            stored += 1
    return stored
