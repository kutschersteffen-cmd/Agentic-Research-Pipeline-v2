"""Period planning (E65): which periods a document should cover, from its text alone. No model call.
The plan is a hint for extraction; it never overrides a period the text resolved."""

from __future__ import annotations

import re

from arp.db.doc_identity import reporting_year, reporting_year_is_sure
from arp.normalise.period import resolve_period
from arp.schemas.common import PeriodPlan, SourceDocument

MAX_COMPARATIVES = 4
_SPLIT_YEAR = re.compile(r"(?<!\d)(20\d\d) ?[-–/] ?(?:20)?(\d\d)(?!\d)")  # "2025-26", "2025/2026"
_YEAR = re.compile(r"(?<!\d)20\d\d(?!\d)")
_NAMES_ITS_YEAR = re.compile(r"year ended|financial year|fiscal year|geschäftsjahr|report 20", re.I)


def _end(year: int, fye: str | None) -> str | None:
    d = resolve_period(f"FY{year}", fiscal_year_end=fye).end
    return d.isoformat() if d else None


def _split_year(doc: SourceDocument, fye: str | None) -> int | None:
    """The year a report "2025-26" ends in: 2026. Only for a company whose year does not end with the calendar year.
    The title decides where it names a year; else a line that names the report's year, or a table's heading ("2025-26  2024-25").
    An outlook or a plan names later years, so no other line counts."""
    if fye in (None, "12-31"):
        return None
    if _YEAR.search(doc.title):
        return next(iter(_split_ends(doc.title)), None)
    for line in doc.full_text[:3000].splitlines():
        ends = _split_ends(line)
        if ends and (_NAMES_ITS_YEAR.search(line) or ends[1:2] == [ends[0] - 1]):
            return ends[0]
    return None


def _split_ends(text: str) -> list[int]:
    return [int(m[1]) + 1 for m in _SPLIT_YEAR.finditer(text) if (int(m[1]) + 1) % 100 == int(m[2])]


def _token(year: int, split: bool) -> str:
    """How the text names `year`; `split`: as "2025-26" for 2026, where the "2025" alone does not name 2025."""
    if not split:
        return rf"(?<!\d){year}(?!\d)"
    joined = r" ?[-–/] ?(?:20)?"
    return rf"(?<!\d)(?:{year}(?!{joined}{(year + 1) % 100:02d}(?!\d))|{year - 1}{joined}{year % 100:02d})(?!\d)"


def plan_periods(doc: SourceDocument, *, fiscal_year_end: str | None, recorded: set[str]) -> PeriodPlan:
    # ponytail: year-token heuristic, use parsed table headers once the parser exposes tables
    split = _split_year(doc, fiscal_year_end)
    year = split or reporting_year(doc.title, doc.full_text)
    if year is None or not (split or reporting_year_is_sure(doc.title, doc.full_text)):  # no year is better than a wrong one
        return PeriodPlan()
    text = doc.full_text
    lines = text.splitlines()
    comparatives: list[str] = []
    for y in range(year - 1, year - MAX_COMPARATIVES - 1, -1):
        token = _token(y, bool(split))
        header = any(re.search(_token(year, bool(split)), ln) and re.search(token, ln) for ln in lines)
        stated = header or re.search(rf"FY ?{y}(?!\d)|year ended[^\n]*{token}", text, re.I)
        if stated and (end := _end(y, fiscal_year_end)):
            comparatives.append(end)
    current = _end(year, fiscal_year_end)
    planned = [p for p in (current, *comparatives) if p]
    return PeriodPlan(current=current, comparatives=comparatives, missing=[p for p in planned if p not in recorded])


def union_planned(docs: list[SourceDocument]) -> list[str]:
    return sorted({p for d in docs if d.period_plan for p in d.period_plan.planned}, reverse=True)
