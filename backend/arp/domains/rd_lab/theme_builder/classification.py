"""The Classification of a list (spec theme-lab-values, slice 2): what kind of company each one is, from the values that count.

The rules stand here and nowhere else. The values that count are the clear and the doubtful ones and those a person approved or corrected, never a
rejected one. A company gets the best kind of its activities, in the order of `KINDS`; of two equal ones the activity of its rating.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.domains.rd_lab.theme_builder.values_decisions import NAMESPACE
from arp.domains.rd_lab.theme_builder.values_view import ThemeValueRow, ThemeValuesView
from arp.research.company_links import LINK_NAMES, LINK_TYPES

Kind = Literal["pure_play", "growing", "investing", "market", "early", "unknown"]
DecidedBy = Literal["revenue", "volume", "capacity", "capex", "stage", "milestone", "programme", "nothing"]
KINDS: tuple[Kind, ...] = ("pure_play", "growing", "investing", "market", "early", "unknown")  # the order the rules are tried in
COLUMNS = ("revenue_share", "revenue_change", "volume_change", "capex_share", "capacity_change", "milestone")
NOT_NAMED = "Not named"
NO_KEYS = "The schema has none of the values the rules need."
NOTHING = "The report states none of the values the rules need."
PLANNED_KEY = "capacity_planned"  # a schema that splits installed and planned capacity: planned above 0 counts as new capacity
EARLY_MILESTONES = ("lab", "pilot", "demonstration")
SELLING_MILESTONES = ("first_commercial", "series_production")
# The keys of the values the rules read; a schema without any of them gives `unknown` with `NO_KEYS`.
RULE_KEYS = (
    "revenue_pct", "revenue_amount", "stage_commercial", "milestone", "stage_ideation", "stage_innovation", "rd_programme", "revenue_change_pct",
    "volume_change_pct", "capacity_change_pct", "capex_pct", "capacity", PLANNED_KEY)
_COUNTING = ("clear", "doubtful")
_GROWTH = (("revenue", "revenue_change", "Its revenue from it"), ("volume", "volume_change", "Its volume"), ("capacity", "capacity_change", "Its capacity"))


class Limits(BaseModel):
    pure_play: float = 50.0  # the share of revenue from the theme from which a company is a pure play; the only one that is agreed
    growing: float = 10.0  # the change from which a company is growing


class LimitsIn(BaseModel):
    pure_play: float = Field(ge=1, le=100)
    growing: float = Field(ge=1, le=500)


class LimitStore:
    """The limits of a theme version, in `theme_lab_values` under its builder key; a version without any starts with those of the version before."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def get(self, taxonomy_id: str, version: int) -> Limits:
        for v in range(version, 0, -1):
            if stored := self._repo.get(f"{taxonomy_id}:v{v}"):
                return Limits.model_validate(stored)
        return Limits()

    def put(self, taxonomy_id: str, version: int, limits: Limits) -> None:
        self._repo.put(f"{taxonomy_id}:v{version}", limits.model_dump())


class ClassifiedCompany(BaseModel):
    company_id: str
    name: str
    kind: Kind
    reason: str
    decided_by: DecidedBy
    activity: str | None
    role: str
    final: bool  # nothing behind the kind is open: the company, its values and its clear results are decided or approved
    revenue_share: float | None = None
    revenue_change: float | None = None
    volume_change: float | None = None
    capex_share: float | None = None
    capacity_change: float | None = None
    milestone: str | None = None


class ClassificationView(BaseModel):
    state: Literal["off", "not_started", "running", "stopping", "stopped", "failed", "finished"]
    limits: Limits
    preliminary: int  # companies that are not final
    companies: list[ClassifiedCompany]
    stated: dict[str, int]  # for each column how many companies have it


def off_classification(limits: Limits) -> ClassificationView:
    """What is shown while no value was read."""
    return ClassificationView(state="off", limits=limits, preliminary=0, companies=[], stated=dict.fromkeys(COLUMNS, 0))


@dataclass
class Facts:
    """The values of one company for one activity, as the rules read them."""

    revenue_share: float | None = None
    revenue_amount: float | None = None
    on_market: bool = False
    milestone: str | None = None
    research: bool = False
    pilot: bool = False
    programme: bool = False
    revenue_change: float | None = None
    volume_change: float | None = None
    capacity_change: float | None = None
    capex_share: float | None = None
    capacity_text: str | None = None
    planned: float | None = None
    planned_text: str | None = None

    @property
    def sells(self) -> bool:
        return bool((self.revenue_share or 0) > 0 or (self.revenue_amount or 0) > 0 or self.on_market or self.milestone in SELLING_MILESTONES)


@dataclass
class Verdict:
    kind: Kind
    decided_by: DecidedBy
    reason: str


def _number(row: ThemeValueRow | None) -> float | None:
    if row is None or row.value is None or isinstance(row.value, bool):
        return None
    try:
        return float(row.value)
    except (TypeError, ValueError):
        return None


def _capacity_text(row: ThemeValueRow | None) -> str | None:
    """The capacity as the report prints it; a corrected one with the number of the person, still planned if the report says so."""
    if row is None or row.value is None:
        return None
    if row.decision is None or row.decision.state != "corrected":
        return row.text or str(row.value)
    planned = "planned" if "planned" in (row.text or "").casefold() else None
    return " ".join(part for part in (f"{_number(row):,.10g}", row.unit, planned) if part)


def facts_of(rows: dict[str, ThemeValueRow], share_low: float | None = None) -> Facts:
    """`rows`: the counting rows of one activity by key. `share_low`: the lower end of the revenue share of the company reading, for a company's own activity."""
    def yes(key: str) -> bool:
        return (row := rows.get(key)) is not None and row.value is True

    revenue = _number(rows.get("revenue_pct"))
    milestone = rows.get("milestone")
    return Facts(
        revenue_share=revenue if revenue is not None else share_low, revenue_amount=_number(rows.get("revenue_amount")), on_market=yes("stage_commercial"),
        milestone=str(milestone.value) if milestone is not None and milestone.value is not None else None, research=yes("stage_ideation"), pilot=yes("stage_innovation"),
        programme=(row := rows.get("rd_programme")) is not None and row.value is not None, revenue_change=_number(rows.get("revenue_change_pct")),
        volume_change=_number(rows.get("volume_change_pct")), capacity_change=_number(rows.get("capacity_change_pct")), capex_share=_number(rows.get("capex_pct")),
        capacity_text=_capacity_text(rows.get("capacity")), planned=_number(rows.get(PLANNED_KEY)),
        planned_text=_capacity_text(rows.get(PLANNED_KEY)))


def _pct(value: float) -> str:
    return f"{value:g} %"


def _no_growth(limits: Limits) -> str:
    return f"No growth of {_pct(limits.growing)} or more is stated."


def _milestone_name(milestone: str) -> str:
    return milestone.replace("_", " ")


def _growing(f: Facts, limits: Limits) -> Verdict | None:
    if not f.sells:
        return None
    for decided_by, attr, who in _GROWTH:
        change = getattr(f, attr)
        if change is not None and change >= limits.growing:
            return Verdict("growing", decided_by, f"It sells already. {who} changed by {change:+g} %. The limit is +{limits.growing:g} %.")  # type: ignore[arg-type]
    return None


def _investing(f: Facts) -> Verdict | None:
    if f.capex_share is not None and f.capex_share > (f.revenue_share or 0):
        why = "its revenue share is not stated." if f.revenue_share is None else f"but only {_pct(f.revenue_share)} of its revenue comes from it."
        return Verdict("investing", "capex", f"{_pct(f.capex_share)} of its CapEx goes into the business, {why}")
    if f.capacity_text is not None and "planned" in f.capacity_text.casefold():
        return Verdict("investing", "capacity", f"It plans new capacity: {f.capacity_text}.")
    if f.planned is not None and f.planned > 0:
        return Verdict("investing", "capacity", f"It plans new capacity: {f.planned_text}.")
    return None


def _market(f: Facts, limits: Limits) -> Verdict | None:
    if not f.sells:
        return None
    if (f.revenue_share or 0) > 0:
        return Verdict("market", "revenue", f"{_pct(f.revenue_share or 0)} of its revenue comes from it. {_no_growth(limits)}")
    if (f.revenue_amount or 0) > 0:
        return Verdict("market", "revenue", f"It states revenue from it. {_no_growth(limits)}")
    if f.on_market:
        return Verdict("market", "stage", f"The report shows ongoing sales. {_no_growth(limits)}")
    return Verdict("market", "milestone", f"Milestone: {_milestone_name(f.milestone or '')}. {_no_growth(limits)}")


def _early(f: Facts) -> Verdict | None:
    if f.milestone in EARLY_MILESTONES:
        return Verdict("early", "milestone", f"Milestone: {_milestone_name(f.milestone or '')}. No sales are stated.")
    if f.research:
        return Verdict("early", "stage", "The report shows research on it. No sales are stated.")
    if f.pilot:
        return Verdict("early", "stage", "The report shows a pilot of it. No sales are stated.")
    if f.programme:
        return Verdict("early", "programme", "It names an R&D programme. No sales are stated.")
    return None


def verdict_of(f: Facts, limits: Limits) -> Verdict:
    """The first rule that fits."""
    if f.revenue_share is not None and f.revenue_share >= limits.pure_play:
        return Verdict("pure_play", "revenue", f"{_pct(f.revenue_share)} of its revenue comes from the theme. The limit is {_pct(limits.pure_play)}.")
    found = _growing(f, limits) or _investing(f) or _market(f, limits) or _early(f)
    if found is not None:
        return found
    return Verdict("unknown", "nothing", NOTHING)


def role_of(rating: CompanyRating) -> str:
    """The first proven type of link in the order Makes it, Supplies parts, Runs it, Holds a stake or is a partner, Develops it."""
    proven = {link.type for link in rating.links or []}
    return next((LINK_NAMES[t] for t in LINK_TYPES if t in proven), NOT_NAMED)


def counting_rows(view: ThemeValuesView) -> dict[tuple[str, str | None], dict[str, ThemeValueRow]]:
    """For each company and activity the rows that count, by the key of their value."""
    fields = {f.field_id: f for f in view.fields if f.key is not None}
    found: dict[tuple[str, str | None], dict[str, ThemeValueRow]] = {}
    for row in view.rows:
        field = fields.get(row.field_id)
        if field is not None and row.status in _COUNTING:
            found.setdefault((row.company_id, field.activity_id), {})[field.key or ""] = row
    return found


def value_open(row: ThemeValueRow) -> bool:
    """A doubtful or clear value nobody decided (approving a clear one is a decision)."""
    return row.decision is None and row.status in ("doubtful", "clear")


def classify(
    view: ThemeValuesView, companies: Iterable[CompanyRating], activities: dict[str, set[str]], limits: Limits, company_open: Collection[str] = (),
) -> ClassificationView:
    """`activities`: for each company the activities that count. `company_open`: the companies with an open decision or an unapproved clear result."""
    counted, names = counting_rows(view), {f.activity_id: f.activity for f in view.fields if f.activity_id}
    open_values = {r.company_id for r in view.rows if value_open(r)}
    keyed = any(f.key in RULE_KEYS for f in view.fields)
    classified = []
    for rating in sorted(companies, key=lambda r: r.name.casefold()):
        best: tuple[int, int, Verdict, Facts, str | None] | None = None
        for activity_id in sorted(activities.get(rating.company_id, {rating.activity_id}) | {rating.activity_id}):
            own = activity_id == rating.activity_id
            facts = facts_of(counted.get((rating.company_id, activity_id), {}), rating.share_low if own else None)
            verdict = verdict_of(facts, limits)
            rank = (KINDS.index(verdict.kind), 0 if own else 1)
            if best is None or rank < best[:2]:
                best = (*rank, verdict, facts, activity_id)
        _, _, verdict, facts, activity_id = best  # type: ignore[misc]
        if not keyed:
            verdict = Verdict("unknown", "nothing", NO_KEYS)
        columns = {
            "revenue_share": facts.revenue_share, "revenue_change": facts.revenue_change, "volume_change": facts.volume_change, "capex_share": facts.capex_share,
            "capacity_change": facts.capacity_change, "milestone": facts.milestone}
        classified.append(ClassifiedCompany(
            company_id=rating.company_id, name=rating.name, kind=verdict.kind, reason=verdict.reason, decided_by=verdict.decided_by,
            activity=names.get(activity_id) or rating.activity, role=role_of(rating),
            final=rating.company_id not in company_open and rating.company_id not in open_values, **columns))
    stated = {c: sum(getattr(x, c) is not None for x in classified) for c in COLUMNS}
    return ClassificationView(state=view.state, limits=limits, preliminary=sum(not c.final for c in classified), companies=classified, stated=stated)
