"""Whether ICMA's Green Bond Principles and the European Green Bond Standard name a use of proceeds, with the passage that decides it.

ARP goes by the text alone. Where a standard neither names nor excludes a use, it is `silent`: ICMA's list of categories is
open, so silence is no exclusion. Where the name of the use hides what decides, it `needs_person`: ARP never picks the milder reading. The EU verdict is a comparison for bonds without the European label."""

from __future__ import annotations

import re
from itertools import groupby
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.environmental_goals import MAPPING, goal_of
from arp.domains.argus.green_bonds.model import EnvironmentalGoal, Figure
from arp.domains.argus.green_bonds.shares import NOT_ALLOCATED

Scope = Literal["in_scope", "with_condition", "needs_person", "silent", "out_of_scope", "not_allocated"]
P3, P4 = "Green Bond Principles 2025, p. 3", "Green Bond Principles 2025, p. 4"
GUIDANCE = "ICMA Guidance Handbook, June 2026, question"
ART_4, ART_5 = "EU 2023/2631, Art. 4(1)", "EU 2023/2631, Art. 5(1)"


class Verdict(BaseModel, frozen=True):
    scope: Scope
    reason: str
    source: str


class UseInScope(BaseModel):
    name: str = Field(description="The category, or the name in the report where only one use falls under it.")
    share: float | None = Field(description="Part of the proceeds; null when the report gives no amounts.")
    icma: Verdict
    eu: Verdict
    goal: EnvironmentalGoal | None = Field(default=None, description="What the use is for; null where neither the report nor ICMA's mapping says it.")
    goal_source: str | None = None


UNALLOCATED = (Verdict(scope="not_allocated", reason="May be invested for a time; the issuer says how", source=f"{GUIDANCE} 2.1.4, p. 12"),
               Verdict(scope="not_allocated", reason="Must be allocated in full before the bond matures", source=ART_4))
CATEGORIES = {
    "Alternative Energy": ("Renewable energy", P3), "Electricity Grids": ("Transmission of renewable energy, smart grids", P3), "Energy Efficiency": ("Energy efficiency", P3),
    "Pollution Prevention and Control": ("Pollution prevention and control", P3), "Sustainable Management of Natural Resources": ("Management of living natural resources and land", P4),
    "Low-carbon Transportation": ("Clean transportation", P4), "Sustainable Water and Wastewater Management": ("Water and wastewater management", P4),
    "Climate Change Adaptation": ("Climate change adaptation", P4), "Circular Economy": ("Circular products and processes", P4), "Green Building": ("Buildings that meet a recognised standard or certificate", P4)}

# The first pattern found in the name the report gives the use decides, before its category does.
ICMA: tuple[tuple[str, Verdict], ...] = tuple((pattern, Verdict(scope=scope, reason=reason, source=source)) for pattern, scope, reason, source in (
    (r"employment|social hous", "out_of_scope", "A social purpose; a Green Bond pays for green projects only", P3),
    (r"power purchase|\bv?ppas?\b|\brepas?\b", "silent", "Purchased electricity is not named, only its production and transmission", P3),
    (r"biomethane|renewable gas", "with_condition", "Only the part of the network that takes renewable gas", P3),
    (r"\bh2-ready|\bgas (distribution|transmission|network|grid)", "silent", "Networks are named for renewable energy only", P3),
    (r"fib(re|er)", "silent", "Telecommunication networks are not named", P3),
    (r"waste[- ]to[- ]energy|incinerat|recovery\) activities", "with_condition", "Waste to energy only where it is energy and emission efficient", P3),
    (r"products dedicated to|component parts", "with_condition", "Components count as enabling projects with a clear benefit", P4),
    (r"\bresearch\b|\br&d\b", "in_scope", "Research is named as supporting expenditure", P3),
    (r"hydro(power|electric)", "in_scope", "Hydropower of any size is possible", f"{GUIDANCE} 2.1.17, p. 15"),
    (r"^eco-efficient (products|solutions)|^sustainable (products|materials)", "with_condition", "Eco-efficient products need a certificate", P4),
    (r"carrying value", "with_condition", "Investors expect actual spending, not the value of assets", f"{GUIDANCE} 2.1.12, p. 13"),
    (r"\bcement|clinker|primary production", "with_condition", "Industry with fossil fuel must disclose more", f"{GUIDANCE} 2.1.18, p. 15"),
    (r"agricultur|farming", "with_condition", "Only environmentally sustainable agriculture", P4),
    (r"district heat", "with_condition", "Heat from fossil fuel must disclose more; the name does not show the fuel", f"{GUIDANCE} 2.1.18, p. 15"),
    (r"^pollution prevention\W+(and )?control$", "needs_person", "Only the category is named; it can hold waste to energy and fossil plants", P3),
))
EU: tuple[tuple[str, Verdict], ...] = tuple((pattern, Verdict(scope="out_of_scope", reason=reason, source=source)) for pattern, reason, source in (
    (r"employment|social hous", "A social purpose is no activity of the taxonomy", ART_4),
    (r"power purchase|\bv?ppas?\b|\brepas?\b", "Purchased electricity is no asset and none of the operating costs listed (ARP's reading)", f"{ART_4}; EU 2021/2178, Annex I, 1.1.3"),
    (r"waste[- ]to[- ]energy|incinerat", "Burning mixed waste is on no list; at most within the 15 % left open", ART_5),
    (r"fib(re|er)", "Telecommunication networks are on no list; at most within the 15 % left open", ART_5),
    (r"agricultur|farming", "Farming is on no list; at most within the 15 % left open", ART_5),
    (r"\bepc\W+b\b", "Energy class B is not enough: class A or the best 15 % are needed", f"{ART_4}; activity 7.7"),
))
# Asked only where the report does not call the proceeds aligned.
EU_UNCLEAR = re.compile(r"circular economy adapted|eco-efficient (products|solutions)|^sustainable (products|materials)")
EU_WHICH_PRODUCT = Verdict(scope="needs_person", reason="Only some products are on a list, such as plastic packaging and electronics", source="EU 2023/2486, Annex II, 1.1 and 1.2")
TOO_BROAD = Verdict(scope="silent", reason="Described too broadly to match a category", source=P3)
EU_STATED = Verdict(scope="in_scope", reason="The report calls the proceeds aligned with the taxonomy", source=ART_4)
EU_OPEN = Verdict(scope="with_condition", reason="Only with proof that the activity meets the taxonomy", source=ART_4)


def verdicts(use: Figure, taxonomy_met: bool) -> tuple[Verdict, Verdict]:
    """What ICMA and the EU standard say. `taxonomy_met`: the documents call the proceeds as a whole aligned."""
    if use.category == NOT_ALLOCATED:
        return UNALLOCATED
    name = (use.label or use.category or "").lower()
    icma = _first(ICMA, name)
    if icma is None:
        reason, source = CATEGORIES.get(use.category or "", (None, None))
        icma = Verdict(scope="in_scope", reason=reason, source=source) if reason else TOO_BROAD
    unstated = EU_WHICH_PRODUCT if EU_UNCLEAR.search(name) else EU_OPEN
    return icma, _first(EU, name) or (EU_STATED if taxonomy_met else unstated)


def _first(table: tuple[tuple[str, Verdict], ...], name: str) -> Verdict | None:
    return next((verdict for pattern, verdict in table if re.search(pattern, name)), None)


def uses_in_scope(uses: list[Figure], taxonomy_met: bool, stated: dict[str | None, Figure] | None = None, allocated_share: float = 1, rejected: float = 0) -> list[UseInScope]:
    """One row for each category and pair of verdicts, the largest part first, and one for the proceeds not allocated yet.
    `stated`: the goals the report names itself. `rejected`: the uses a person took out; no row shows them."""
    stated = stated or {}
    def key(row: tuple[Figure, tuple[Verdict, Verdict]]) -> tuple[str, str, str]:
        return row[0].category or "", row[1][0].reason, row[1][1].reason
    judged = sorted(((use, verdicts(use, taxonomy_met)) for use in uses), key=key)
    total = sum(use.value or 0 for use in uses) + rejected
    rows = []
    for _, group in groupby(judged, key):
        same = list(group)
        first, (icma, eu) = same[0]
        amount = sum(use.value or 0 for use, _ in same)
        goal, said = goal_of(first.category, stated), stated.get(first.category)
        rows.append(UseInScope(goal=goal, goal_source=f"{said.document}, page {said.page}: “{said.quote}”" if said else MAPPING if goal else None, name=(first.label if len(same) == 1 else None) or first.category or "Other", share=amount / total * allocated_share if total else None, icma=icma, eu=eu))
    if total and allocated_share < 1:
        rows.append(UseInScope(name=NOT_ALLOCATED, share=1 - allocated_share, icma=UNALLOCATED[0], eu=UNALLOCATED[1]))
    return sorted(rows, key=lambda row: -(row.share or 0))
