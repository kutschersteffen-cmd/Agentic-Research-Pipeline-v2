"""Two values of a meeting page that ARP has read but nobody stored as a meeting fact (spec six-severe-ux-findings, slice 6): whether chair and CEO
are one person, from the quote of a grounded `roles` fact, and the CEO's total pay as Argus read it. Nothing here writes, and no rule reads either."""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import Company, CompanyFact, FactStatus, FieldObservation, ReviewItem, ReviewItemObservation
from arp.db.postgres_models import VoteDocumentModel, VoteMeetingModel

PAY_FIELD, ROLE_FIELD = "fp_exec_total_pay", "fp_exec_role"
_US = {"US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"}
_PAY_MONTHS = 15  # a pay figure counts for a meeting at most this many months after its period ended
_CHAIR, _CEO = r"chair(?:man|woman|person)?", r"(?:ceo|chief executive officer)"
_PAIR = re.compile(rf"\b{_CHAIR}(?:\s+of\s+the\s+board)?(?:\s*,\s*president)?\s+(?:and|&)\s+{_CEO}\b")
_COMBINED = re.compile(r"\bcombined\b")
_NOT_ONE = re.compile(r"\b(?:not|separate|separated|separately|different|two|former|formerly|previously|until)\b")
_LESSER = re.compile(rf"\b(?:vice|lead)[\s-]+{_CHAIR}\b")


def says_combined(quote: str | None) -> bool:
    """Whether a quote says that one person is chair and CEO. Capitals do not matter."""
    text = " ".join((quote or "").lower().split())
    if _NOT_ONE.search(text) or _LESSER.search(text):
        return False
    named = re.search(rf"\b{_CHAIR}\b", text) and re.search(rf"\b{_CEO}\b", text)
    return bool(_PAIR.search(text) or (_COMBINED.search(text) and named))


def chair_ceo(facts: list[dict]) -> tuple[bool | None, str | None]:
    """`(combined, fact id)`: the stored fact (no id), else true from the newest grounded `roles` fact of a board chair whose quote says so, else None."""
    stored = [f for f in facts if f["fact_key"] == "chair_ceo_combined" and f["grounded"] and f["director_name"] is None and f["value_bool"] is not None]
    if stored:
        return stored[-1]["value_bool"], None
    chairs = [f for f in facts if f["fact_key"] == "roles" and f["grounded"] and "board_chair" in (f["value_text"] or "").split(",") and says_combined(f["quote"])]
    return (True, chairs[-1]["fact_id"]) if chairs else (None, None)


def _months_before(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _usd(fact: CompanyFact, unit: str | None, us: bool) -> float | None:
    """The amount of a pay fact in US dollars, or None. A bare "$" has no canonical unit (which dollar only the report says); it counts as US
    dollars only for a US company (`us`)."""
    if fact.canonical_unit == "USD" and fact.canonical_value is not None:
        return float(fact.canonical_value)
    number = isinstance(fact.value, int | float) and not isinstance(fact.value, bool)
    named = (unit or "").strip().upper()
    return float(fact.value) if number and fact.canonical_unit is None and (named in ("USD", "US$") or (named == "$" and us)) else None


def _is_us(s: Session, meeting: VoteMeetingModel) -> bool:
    """Whether the meeting's company is American: its country, else a proxy statement (DEF 14A) stored for it."""
    country = s.scalar(select(Company.country).where(Company.id == meeting.company_uuid))
    if country is not None:
        return country.strip().upper() in _US
    return meeting.company_id is not None and s.scalar(select(VoteDocumentModel.document_id).where(VoteDocumentModel.company_id == meeting.company_id, VoteDocumentModel.form == "DEF 14A").limit(1)) is not None


def ceo_pay_argus(s: Session, meeting: VoteMeetingModel) -> dict | None:
    """`{run_id, item_key, value}` of the CEO's total pay as Argus read it: `value` None while the fact waits for review, else the amount in USD.
    The CEO is the person whose current role for the same period is "ceo"; the newest period within 15 months before the meeting counts, and
    two CEOs for it give None."""
    if meeting.company_uuid is None or meeting.meeting_date is None:
        return None
    day = meeting.meeting_date.date()
    rows = s.execute(select(CompanyFact, FieldObservation.unit).join(FieldObservation, FieldObservation.id == CompanyFact.observation_id).where(
        CompanyFact.company_id == meeting.company_uuid, CompanyFact.field_id == PAY_FIELD, CompanyFact.valid_to.is_(None),
        CompanyFact.period_end >= _months_before(day, _PAY_MONTHS), CompanyFact.period_end <= day)).all()
    us = _is_us(s, meeting) if rows else False
    pays = [(f, amount) for f, unit in rows if (amount := _usd(f, unit, us)) is not None]
    roles = {(r.basis, r.period_end) for r in s.scalars(select(CompanyFact).where(
        CompanyFact.company_id == meeting.company_uuid, CompanyFact.field_id == ROLE_FIELD, CompanyFact.valid_to.is_(None))) if str(r.value).lower() == "ceo"}
    ceos = [(p, a) for p, a in pays if (p.basis, p.period_end) in roles]
    if not ceos:
        return None
    newest = max(p.period_end for p, _ in ceos)
    ceos = [(p, a) for p, a in ceos if p.period_end == newest]
    if len(ceos) != 1:
        return None
    fact, amount = ceos[0]
    item = s.scalar(select(ReviewItem).join(ReviewItemObservation, ReviewItemObservation.review_item_id == ReviewItem.id)
                    .where(ReviewItemObservation.observation_id == fact.observation_id).order_by(ReviewItem.id.desc()).limit(1))
    item = item or s.scalar(select(ReviewItem).where(ReviewItem.observation_id == fact.observation_id).order_by(ReviewItem.id.desc()).limit(1))
    if item is None:
        return None
    waiting = fact.status in (FactStatus.PENDING_REVIEW, FactStatus.HELD)
    return {"run_id": item.run_id, "item_key": item.item_key, "value": None if waiting else amount}
