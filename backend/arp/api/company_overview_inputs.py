"""Reads what a company's fact sheet shares with the Overview of its page (spec company-page, slice 4)."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy.orm import Session

from arp.core.regions import country_name
from arp.db import company_view as view
from arp.db.company_ledger import ledger, profile_values
from arp.db.company_ledger_models import ClassificationRow, LedgerHead, ValueRow
from arp.domains.stewardiq import war_room
from arp.domains.transition import public as transition
from arp.reporting.standard.company_overview import Overview, Years
from arp.reporting.standard.voting_season import Figures, VoteLine
from arp.schemas.company_profile_fields import DESCRIPTION, EMPLOYEES

_VOTE_WORDS = {"for": "for", "against": "against", "abstain": "abstained", "withhold": "withheld", "split": "split"}


_THEME_NAME = {"cyber": "Cyber security", "geopolitical": "Geopolitics"}


def _day(iso: str | None) -> date | None:
    return date.fromisoformat(iso[:10]) if iso else None


def _day_text(day: date | None) -> str | None:
    return f"{day.day} {day:%b %Y}" if day else None


def _is_agm(meeting: dict) -> bool:
    kind = (meeting["meeting_type"] or "").lower()
    return kind.startswith("annual") or kind == "agm"


def _vote_summary(items: list[dict]) -> str:
    """`11 of 22 against management`, or without such a vote `8 for, 1 abstained`."""
    against = sum(1 for i in items if i["against_management"])
    if against:
        return f"{against} of {len(items)} against management"
    counts = Counter(_VOTE_WORDS.get((i["vote"] or "").lower(), "other") for i in items)
    rest = [w for w in ("against", "abstained", "withheld", "split", "other") if counts[w]]
    return ", ".join(f"{counts[w]} {w}" for w in ("for", *rest))


def _stewardship(session: Session, company_id: UUID, meetings: list[dict], today: date) -> list[tuple[str, str | None]]:
    contacts = [c["occurred_at"] for c in war_room.history(session, company_id, "dialogue")]
    starts = [e["started_at"] for e in war_room.issuer_engagements(session, company_id)]
    past = [d for d in map(_day, [*contacts, *starts]) if d and d <= today]
    agm = next((m for m in meetings if _is_agm(m) and (d := _day(m["meeting_date"])) and d <= today), None)  # newest first
    own = agm is None or agm["source"] == war_room.OWN_VOTES
    return [("Last engagement", _day_text(max(past, default=None)) or "none yet"),
            ("Last AGM", _day_text(_day(agm["meeting_date"])) if agm else "none yet"),
            ("Our votes there" if own else "Votes there", _vote_summary(agm["items"]) + ("" if own else ", from the fund filing") if agm else None)]


def votes(meetings: list[dict], company: str) -> tuple[Figures, list[VoteLine]]:
    """The figures of these meetings and one line per item voted against management."""
    items = [(m, i) for m in meetings for i in m["items"]]
    against = [(m, i) for m, i in items if i["against_management"]]
    figures = Figures(len({m["meeting_id"] for m, _ in items}), len(items), sum(1 for _, i in items if i["vote"]), len(against),
                      round(100 * len(against) / len(items), 2) if items else 0.0)
    return figures, [VoteLine(company, _day(m["meeting_date"]), i["item_number"], i["description"], i["vote"], i["rationale"]) for m, i in against]


def _industry(rows: list[ClassificationRow]) -> str | None:
    titled = [r for r in rows if r.title]
    return next((r.title for scheme in ("GICS", "NACE") for r in titled if r.scheme.startswith(scheme)), None)


def _count_text(value: object) -> str | None:
    """`111,800`; a reviewer's text, such as `about 118,000`, as it was typed."""
    return f"{value:,.0f}" if isinstance(value, int | float) else str(value or "") or None


def _glance(head: LedgerHead, classifications: list[ClassificationRow], employees: ValueRow | None) -> list[tuple[str, str | None]]:
    filing = head.latest_filing
    from_sec = filing is not None and ".sec." in f".{urlsplit(filing.source_url or '').hostname}"  # an uploaded annual report is stored as a 10-K too
    report = " ".join(filter(None, ["Annual report" if filing.doc_type == "10-K" and not from_sec else filing.doc_type, filing.fiscal_year and f"FY{filing.fiscal_year}"])) if filing else None
    isin = next((i.value for i in head.identifiers if i.scheme == "ISIN"), None)
    return [("Industry", _industry(classifications)), ("Sector", head.sector), ("Country", country_name(head.country) if head.country else None),
            ("Employees", _count_text(employees.value) if employees else None), ("Ticker", head.ticker), ("ISIN", isin), ("Latest report", report)]


def _risks(session: Session, company_id: UUID) -> list[tuple[str, int]]:
    themes = Counter(r.theme for r in view.risk_factors(session, company_id).risks if r.theme != "other")
    return [(_THEME_NAME.get(theme, theme.replace("_", " ").capitalize()), n) for theme, n in themes.most_common()]


def _holders(session: Session, company_id: UUID, store, today: date) -> list[tuple[str, float | None]]:
    """The portfolios that hold the company, the largest weight first; none without a store (the reader may not see holdings)."""
    if store is None:
        return []
    names = {p.portfolio_id: p.name for p in store.list_portfolios()}
    held = sorted(view.holders_of(session, company_id, store, today), key=lambda h: -(h.weight_pct or 0))
    return [(names.get(h.holder_id, h.holder_id), h.weight_pct) for h in held]


def read(session: Session, company_id: UUID, metrics: dict[str, Years], meetings: list[dict], store, today: date) -> Overview:
    activities = ledger(session, company_id, "activities", today=today)
    isin = next((i.value for i in activities.head.identifiers if i.scheme == "ISIN"), None)
    ratings = transition.ratings.by_company(f"isin_{isin}" if isin else str(company_id))
    said = profile_values(session, company_id)
    description = said.get(DESCRIPTION)
    return Overview(
        metrics=metrics, description=(description.value, re.sub(r" p\.(\d+)$", r", p. \1", description.source_label)) if description else None,
        rating=(ratings[0]["name"], ratings[0]["letter"]) if ratings and ratings[0]["letter"] else None,
        glance=_glance(activities.head, activities.content.classifications, said.get(EMPLOYEES)),
        stewardship=_stewardship(session, company_id, meetings, today),
        plan_rating=next((r["letter"] for r in ratings if "transition" in r["name"].lower()), None),
        indicators=len(ledger(session, company_id, "transition", today=today).content.rows),
        risks=_risks(session, company_id), holders=_holders(session, company_id, store, today))
