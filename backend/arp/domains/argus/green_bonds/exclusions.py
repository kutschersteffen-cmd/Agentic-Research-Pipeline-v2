"""Whether a bond pays for an activity the Paris-aligned Benchmarks exclude: Delegated Regulation (EU) 2020/1818, Article 12(1).

The regulation speaks of a company's revenues. For a green bond ESMA looks at the activities the bond finances instead, so ARP takes
the uses of the proceeds. A name can only show that a person has to look, never that a bond is excluded. ESMA needs no such look for
a European Green Bond. How an issuer behaves, point (c), is never seen in the proceeds: that needs a source on the issuer."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.model import Figure, Pool, Relation
from arp.domains.argus.green_bonds.shares import NOT_ALLOCATED

State = Literal["fine", "person", "open", "not_needed"]
FIELD = "issuer_conduct"  # a statement: a source that says whether the issuer breaks the UN or OECD rules; `value_text` is a State
WITHOUT_REPORT = 2  # years after the issue
SOURCE = "EU 2020/1818, Art. 12(1)"
CONDUCT = "The issuer breaks the UN Global Compact or the OECD Guidelines"
NOT_NEEDED = "A European Green Bond needs no such check"


class Activity(BaseModel, frozen=True):
    point: str
    name: str
    pattern: str
    limit: float = Field(description="Part of the proceeds from which a person has to look.")


# Biomethane and other renewable gas is no fossil fuel. Heat and power from waste, biomass or water can emit more than 100 g per kWh.
ACTIVITIES = (
    Activity(point="a", name="Prohibited weapons", pattern=r"weapon|munition|land ?mines?\b", limit=0),
    Activity(point="b", name="Tobacco", pattern=r"tobacco", limit=0),
    Activity(point="d", name="Hard coal and lignite", pattern=r"\bcoal\b|lignite", limit=0.01),
    Activity(point="e", name="Oil fuels", pattern=r"\boil\b|petroleum|\bdiesel\b|fossil fuel", limit=0.1),
    Activity(point="f", name="Gas", pattern=r"natural gas|\bfossil gas|h2-ready|\bgas (distribution|transmission|network|grid|infrastructure)(?!.*biomethane)", limit=0.5),
    Activity(point="g", name="Electricity above 100 g CO2 for each kWh", limit=0.5,
             pattern=r"gas[- ](fired|turbine|power)|bio-?energy|biomass|hydro(power|electric)|^hydro$|waste[- ]to[- ]energy|incinerat|cogeneration"),
)


class ExclusionRow(BaseModel):
    point: str
    name: str
    share: float | None = Field(description="Part of the allocated proceeds whose name points to the activity; null where the report gives no amounts.")
    limit: float
    state: State
    uses: list[str] = Field(description="The uses that point to it, as the report names them.")


class Exclusions(BaseModel):
    """`state` is about the financed activities; the conduct of the issuer stands beside it."""

    state: State
    note: str = Field(description="What the state rests on.")
    rows: list[ExclusionRow] = []
    conduct: State
    conduct_note: str


def exclusions(pools: list[tuple[Relation, Pool]], european_label: bool, issue_year: int | None, year: int) -> Exclusions:
    conduct, conduct_note = _conduct([p for _, p in pools])
    if european_label:
        return Exclusions(state="not_needed", note=NOT_NEEDED, conduct="not_needed", conduct_note=NOT_NEEDED)
    said = {"conduct": conduct, "conduct_note": conduct_note}
    if any(relation == "covers" and pool.report_state == "read" for relation, pool in pools):
        uses = next((found for relation, pool in pools if relation == "covers" and (found := _uses(pool))), None)
        if uses is None:
            return Exclusions(state="open", note="The report does not split the proceeds by use", **said)
        return _judged(uses, "The uses of the proceeds in the report", said)
    if issue_year is not None and year - issue_year >= WITHOUT_REPORT:
        return Exclusions(state="person", note=f"Issued in {issue_year}, and ARP has no report that covers it", **said)
    planned = next((found for _, pool in pools if (found := _uses(pool))), None)
    if planned is None:
        return Exclusions(state="open", note="No report yet that shows the uses", **said)
    return _judged(planned, "The uses of an older bond of the issuer; this bond has no report yet", said)


def _uses(pool: Pool) -> list[Figure]:
    return [f for f in pool.figures if f.field == "use_of_proceeds" and f.category != NOT_ALLOCATED and not f.left_out]


def _judged(uses: list[Figure], basis: str, said: dict) -> Exclusions:
    total = sum(f.value or 0 for f in uses)
    rows = []
    for activity in ACTIVITIES:
        found = [f for f in uses if re.search(activity.pattern, f"{f.label or ''}", re.I) or re.search(activity.pattern, f.category or "", re.I)]
        share = sum(f.value or 0 for f in found) / total if total else None
        above = bool(found) and (share is None or share >= activity.limit)
        rows.append(ExclusionRow(point=activity.point, name=activity.name, limit=activity.limit, share=share, state="person" if above else "fine",
                                 uses=[f.label or f.category or "" for f in found]))
    hits = [r.name for r in rows if r.state == "person"]
    return Exclusions(state="person" if hits else "fine", note=f"{basis}: {', '.join(hits)}" if hits else basis, rows=rows, **said)


def _conduct(pools: list[Pool]) -> tuple[State, str]:
    stated = next((f for p in pools for f in p.figures if f.field == FIELD and f.value_text in ("fine", "person")), None)
    if stated is None:
        return "open", "ARP has no source on the conduct of the issuer"
    return stated.value_text, f"{stated.label or stated.document}, page {stated.page}: “{stated.quote}”"  # type: ignore[return-value]
