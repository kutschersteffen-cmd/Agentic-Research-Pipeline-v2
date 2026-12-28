"""How far each use of the proceeds follows the EU taxonomy, and the parts a Green Asset Ratio asks for.

Each use belongs to one activity of the Climate Delegated Act (EU) 2021/2139 (CCM) or the Environmental Delegated Act (EU) 2023/2486
(CE). Its level says how good the proof for the climate criterion of that activity is. For some activities the technology is the
criterion, so the name of the use is the proof. For all others a passage of the report must give the value or the check:
statements of the field `taxonomy_use` hold it, for one use whose ref is their category or for all uses without other proof. `taxonomy_activity` names an activity the name of the use does not show, and
`taxonomy_test` holds the proof for the two tests that follow. A use counts as met from the level `evidenced`."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.model import Figure, Pool
from arp.domains.argus.green_bonds.shares import NOT_ALLOCATED, rejected_part

USE, ACTIVITY, TEST = "taxonomy_use", "taxonomy_activity", "taxonomy_test"
FIELDS = {USE, ACTIVITY, TEST}
ProofLevel = Literal["confirmed", "evidenced", "claimed", "open", "below", "no_activity"]
Role = Literal["enabling", "transitional", "own"]
MET: tuple[ProofLevel, ...] = ("confirmed", "evidenced")
NO_ACTIVITY = "none"


class ActivityRule(BaseModel, frozen=True):
    code: str
    name: str
    asks: str = Field(description="What the climate criterion asks for, in short.")
    role: Role = "own"
    by_name: bool = Field(default=False, description="The technology is the criterion, so the name of the use proves it.")


RULES = {r.code: r for r in (
    ActivityRule(code="CCM 1.3", name="Forest management", asks="Forest plan for ten years and a climate benefit analysis"),
    ActivityRule(code="CCM 3.3", name="Zero-emission vehicles, production", asks="No CO2 from the vehicle itself", role="enabling"),
    ActivityRule(code="CCM 3.7", name="Cement", asks="At most 0.469 t CO2 for each t of cement", role="transitional"),
    ActivityRule(code="CCM 3.8", name="Aluminium", asks="Recycled, or below the limits for CO2 and electricity", role="transitional"),
    ActivityRule(code="CCM 3.18", name="Car components", asks="Essential for the environmental performance of zero-emission vehicles", role="enabling"),
    ActivityRule(code="CCM 4.x", name="Renewable energy, technology not named", asks="The technology"),
    ActivityRule(code="CCM 4.1-4.3", name="Solar and wind power", asks="The technology itself", by_name=True),
    ActivityRule(code="CCM 4.5", name="Hydropower", asks="Run-of-river, or at most 100 g CO2 for each kWh"),
    ActivityRule(code="CCM 4.8/4.24", name="Bioenergy", asks="Origin of the biomass and at least 80 % less CO2"),
    ActivityRule(code="CCM 4.9", name="Electricity grids", asks="Part of the interconnected European grid, or mostly new plants below 100 g CO2 for each kWh", role="enabling"),
    ActivityRule(code="CCM 4.10", name="Electricity storage", asks="The technology itself", role="enabling", by_name=True),
    ActivityRule(code="CCM 4.14", name="Networks for renewable gas", asks="Built, converted or refitted for hydrogen or low-carbon gas"),
    ActivityRule(code="CCM 4.15", name="District heating networks", asks="An efficient system"),
    ActivityRule(code="CCM 4.26-4.28", name="Nuclear power", asks="At most 100 g CO2 for each kWh and a plan for the waste", role="transitional"),
    ActivityRule(code="CCM 4.29-4.31", name="Power and heat from fossil gas", asks="At most 270 g CO2 for each kWh and in place of a worse plant", role="transitional"),
    ActivityRule(code="CCM 5.1-5.4", name="Water and wastewater", asks="Electricity used for each m3, or less leakage"),
    ActivityRule(code="CCM 5.5/5.9", name="Collection and recovery of waste", asks="Collected separately, at least 50 % recovered"),
    ActivityRule(code="CCM 6.1", name="Passenger rail", asks="No CO2 from the train itself"),
    ActivityRule(code="CCM 6.5", name="Cars", asks="At most 50 g CO2 for each km until 2025, then none"),
    ActivityRule(code="CCM 6.14", name="Rail infrastructure", asks="Electrified, or for trains without CO2", role="enabling"),
    ActivityRule(code="CCM 6.15", name="Charging points", asks="The technology itself", role="enabling", by_name=True),
    ActivityRule(code="CCM 6.x", name="Transport, vehicle not named", asks="No CO2 from the vehicle, or below its limit"),
    ActivityRule(code="CCM 7.1/7.7", name="New and existing buildings", asks="Energy class A, best 15 % or 10 % below the nearly zero-energy standard"),
    ActivityRule(code="CCM 7.2", name="Renovation of buildings", asks="At least 30 % less primary energy", role="transitional"),
    ActivityRule(code="CCM 7.3-7.6", name="Efficient equipment in buildings", asks="A measure on the list", role="enabling"),
    ActivityRule(code="CE 5.5", name="Product as a service and reuse", asks="Reused many times, with proof"),
)}

# The first pattern found in the name of the use decides, before its category does.
BY_NAME: tuple[tuple[str, str], ...] = (
    (r"employment|social hous|waste[- ]to[- ]energy|incinerat|agricultur|farming|fib(re|er)", NO_ACTIVITY),
    (r"nuclear", "CCM 4.26-4.28"),
    (r"gas[- ](fired|turbine|power)|natural gas", "CCM 4.29-4.31"),
    (r"h2-ready|\bgas (distribution|transmission|network|grid)|gas networks", "CCM 4.14"),
    (r"\bcement|clinker", "CCM 3.7"),
    (r"alumini?um", "CCM 3.8"),
    (r"r&r|\bwaste\b", "CCM 5.5/5.9"),
    (r"water", "CCM 5.1-5.4"),
    (r"forest|natural carbon|nursery|living natural", "CCM 1.3"),
    (r"mixed renewables|power purchase|\bv?ppas?\b|\brepas?\b", "CCM 4.x"),
    (r"^(?!.*vessel).*(photovolt|solar|\bpv\b|\bwind\b|\bcsp\b)", "CCM 4.1-4.3"),
    (r"hydro(power|electric)|^hydro$", "CCM 4.5"),
    (r"bio-?(energy|mass|gas|methane)", "CCM 4.8/4.24"),
    (r"storage|batter(y|ies)(?! electric)", "CCM 4.10"),
    (r"charging", "CCM 6.15"),
    (r"district heat|heat/cold", "CCM 4.15"),
    (r"battery electric|electric (cars|vehicles)", "CCM 6.5"),
    (r"smart meter", "CCM 7.3-7.6"),
    (r"electricity (distribution|transmission)|\bgrids?\b|\bhvdc\b", "CCM 4.9"),
)
BY_CATEGORY = {
    "Electricity Grids": "CCM 4.9", "Alternative Energy": "CCM 4.x", "Low-carbon Transportation": "CCM 6.x", "Green Building": "CCM 7.1/7.7", "Energy Efficiency": "CCM 7.3-7.6",
    "Sustainable Management of Natural Resources": "CCM 1.3", "Sustainable Water and Wastewater Management": "CCM 5.1-5.4"}
_BUILDINGS = "CCM 7.1/7.7"
_CLASS_B = re.compile(r"\bepc\W+b\b", re.I)
_GOOD_CLASS = re.compile(r"\bepc\W+a\b|\blabel a\b|\ba-label|top 15|\bnzeb", re.I)
_RENOVATION = re.compile(r"renovat|refurb|retrofit", re.I)


class TaxonomyUse(BaseModel):
    name: str
    share: float = Field(description="Part of the proceeds.")
    activity: str | None = Field(description="Code and name of the activity; null where the name of the use does not show one.")
    role: Role | None
    level: ProofLevel
    why: str = Field(description="What proves it, or what the criterion asks for and the report does not say.")
    document: str | None = None
    document_url: str | None = None
    page: int | None = None
    quote: str | None = None


class TaxonomyTest(BaseModel):
    key: Literal["dnsh", "safeguards"]
    level: ProofLevel
    share: float = Field(description="Part of the proceeds the statement covers.")
    why: str | None = None
    document: str | None = None
    document_url: str | None = None
    page: int | None = None
    quote: str | None = None


class GreenAssetRatio(BaseModel):
    """Parts of the proceeds a bank would enter for the bond. `aligned`: all three tests have proof; the two tests are taken over the
    whole proceeds, so it is the most the proof can cover."""

    climate: float = Field(description="Climate criterion of the activity met, with proof.")
    claimed: float = Field(description="Called aligned, without proof.")
    aligned: float
    enabling: float = Field(description="Of the climate part.")
    transitional: float = Field(description="Of the climate part.")
    nuclear: float = Field(description="Of the proceeds, whatever the level.")
    gas: float = Field(description="Of the proceeds, whatever the level.")


class TaxonomyProfile(BaseModel):
    uses: list[TaxonomyUse]
    tests: list[TaxonomyTest]
    ratio: GreenAssetRatio


def taxonomy(pool: Pool) -> TaxonomyProfile | None:
    """None where the report does not split the proceeds by use in amounts."""
    parts = [f for f in pool.figures if f.field == "use_of_proceeds" and f.value and not f.left_out]
    total, uses = sum(f.value or 0 for f in parts) + rejected_part(pool, "use_of_proceeds", parts), [f for f in parts if f.category != NOT_ALLOCATED]
    if not uses:
        return None
    rows = [row for f in uses for row in _levels(f, (f.value or 0) / total * pool.allocated_share, pool)]
    tests = [_test(key, pool) for key in ("dnsh", "safeguards")]
    return TaxonomyProfile(uses=sorted(rows, key=lambda r: -r.share), tests=tests, ratio=_ratio(rows, tests))


def activity_of(use: Figure, pool: Pool) -> str | None:
    """The code of the activity, `none` where no activity of the taxonomy fits, None where the name does not show it."""
    said = next((f for f in pool.figures if f.field == ACTIVITY and f.category == use.ref), None)
    if said:
        return said.value_text
    name = (use.label or "").lower()
    code = next((code for pattern, code in BY_NAME if re.search(pattern, name)), None) or BY_CATEGORY.get(use.category or "")
    return "CCM 7.2" if code == _BUILDINGS and _RENOVATION.search(name) else code


def _levels(use: Figure, share: float, pool: Pool) -> list[TaxonomyUse]:
    """One row for each part of a use with its own level."""
    code = activity_of(use, pool)
    rule = RULES.get(code or "")
    base = {"name": use.label or use.category or "", "activity": f"{rule.code} {rule.name}" if rule else None, "role": rule.role if rule else None}
    said = [f for f in pool.figures if f.field == USE and f.category == use.ref]
    rows = [TaxonomyUse(**base, share=share * (f.value or 100) / 100, level=f.value_text, why=f.label or "", **_place(f)) for f in said]
    left = share - sum(r.share for r in rows)
    if left > 1e-9:
        rows.append(TaxonomyUse(**base, share=left, **_without_statement(use, code, rule, pool)))
    return rows


def _without_statement(use: Figure, code: str | None, rule: ActivityRule | None, pool: Pool) -> dict:
    if code == NO_ACTIVITY:
        return {"level": "no_activity", "why": "On no list of the taxonomy", **_place(use)}
    if rule and rule.by_name:
        return {"level": "evidenced", "why": "The technology is the criterion", **_place(use)}
    if code == _BUILDINGS and _CLASS_B.search(use.label or ""):
        return {"level": "below", "why": "Energy class B; the criterion asks for class A or the best 15 %", **_place(use)}
    if code == _BUILDINGS and _GOOD_CLASS.search(use.label or ""):
        return {"level": "evidenced", "why": "The report names the energy class", **_place(use)}
    missing = f"Not stated: {rule.asks[0].lower()}{rule.asks[1:]}" if rule else "The name of the use shows no activity"
    whole = next((f for f in pool.figures if f.field == USE and f.category is None), None)
    return {"level": whole.value_text, "why": f"{whole.label}. {missing}", **_place(whole)} if whole else {"level": "open", "why": missing}


def _test(key: Literal["dnsh", "safeguards"], pool: Pool) -> TaxonomyTest:
    said = next((f for f in pool.figures if f.field == TEST and f.category == key), None)
    if said is None:
        return TaxonomyTest(key=key, level="open", share=0)
    return TaxonomyTest(key=key, level=said.value_text, share=(said.value if said.value is not None else 100) / 100, why=said.label, **_place(said))


def _ratio(rows: list[TaxonomyUse], tests: list[TaxonomyTest]) -> GreenAssetRatio:
    def part(*levels: str, role: str | None = None) -> float:
        return sum(r.share for r in rows if r.level in levels and role in (None, r.role))

    def of(codes: str) -> float:
        return sum(r.share for r in rows if (r.activity or "").startswith(codes))

    climate = part(*MET)
    proven = [t.share if t.level in MET else 0 for t in tests]
    return GreenAssetRatio(climate=climate, claimed=part("claimed"), aligned=min(climate, *proven), enabling=part(*MET, role="enabling"), transitional=part(*MET, role="transitional"),
                           nuclear=of("CCM 4.26-4.28"), gas=of("CCM 4.29-4.31"))


def _place(f: Figure) -> dict:
    return {"document": f.document, "document_url": f.document_url, "page": f.page, "quote": f.quote}
