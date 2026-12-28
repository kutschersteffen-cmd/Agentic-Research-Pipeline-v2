"""Which criteria of the ICMA Green Bond Principles and of the European Green Bond Standard a bond meets, as far as ARP can tell.

What only a text can say, such as how projects are selected, comes from statements: figures of the field `criterion` whose
category is the criterion and whose text is the status, with page and quote. The rest follows from the other figures of the
report. For a bond without the European label the second group is only a comparison: nobody promised to meet it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.calculation import not_counted
from arp.domains.argus.green_bonds.checks import PROMISED_SHARE
from arp.domains.argus.green_bonds.environmental_goals import FIELD as MAIN_GOAL
from arp.domains.argus.green_bonds.environmental_goals import stated_goals
from arp.domains.argus.green_bonds.exclusions import FIELD as CONDUCT
from arp.domains.argus.green_bonds.financed_share import FIELD as FINANCED_PART
from arp.domains.argus.green_bonds.model import MEASURES, Figure, Pool, Relation, Rules
from arp.domains.argus.green_bonds.scope import UseInScope, uses_in_scope
from arp.domains.argus.green_bonds.shares import NOT_ALLOCATED, rejected_part, uses_of
from arp.domains.argus.green_bonds.stages import FIELD as STAGE
from arp.domains.argus.green_bonds.statements import FIELD as STATEMENT
from arp.domains.argus.green_bonds.taxonomy import FIELDS as TAXONOMY

FIELD = "criterion"
OPERATING = "operating_costs"  # per cent of the proceeds; without a value the report names such costs but not their part
PROFILE_ONLY = {FIELD, OPERATING, MAIN_GOAL, PROMISED_SHARE, STAGE, FINANCED_PART, CONDUCT, STATEMENT, *TAXONOMY}  # statements, not among the reported figures
Status = Literal["met", "partly", "not_met", "not_due", "not_verifiable"]
Standard = Literal["icma", "eu"]
Found = tuple[Status, str | None]  # with a note where the status alone would puzzle a reader

NAMES: dict[str, tuple[Standard, str]] = {
    "use_of_proceeds": ("icma", "Proceeds go to recognised green categories"),
    "selection": ("icma", "Selection of projects is described"),
    "tracking": ("icma", "Proceeds are tracked"),
    "allocation_report": ("icma", "Report on the use of proceeds"),
    "impact": ("icma", "Impact is reported in figures"),
    "review_before": ("icma", "External review of the framework"),
    "review_after": ("icma", "External review of the report"),
    "eu_taxonomy": ("eu", "Proceeds follow the EU taxonomy, at most 15 % outside"),
    "eu_factsheet": ("eu", "European Green Bond factsheet, reviewed before the issue"),
    "eu_report": ("eu", "Reviewed allocation report in the EU format"),
    "eu_impact": ("eu", "Impact report in the EU format"),
}
NO_IMPACT = {*PROFILE_ONLY, "pool_amount", "use_of_proceeds", "project_region", "eu_taxonomy", "sdg_link"}  # every other field measures an effect
LEAST_ALIGNED = 85  # per cent of the proceeds, Regulation (EU) 2023/2631, Article 5
NO_PERCENT = "The document gives no per cent between 0 and 100, so nobody knows how much is aligned"
MOST_OUTSIDE = 0.01  # of the allocated proceeds: rounding


class Criterion(BaseModel):
    key: str
    standard: Standard
    name: str
    status: Status
    note: str | None = Field(default=None, description="Why the status is not simply met.")
    said_by: str | None = Field(default=None, description="Who says it; null when ARP derived it from the figures of the report.")
    document: str | None = None
    document_url: str | None = None
    page: int | None = None
    quote: str | None = None


class OperatingCosts(BaseModel):
    """The part of the proceeds that pays running costs instead of assets. No criterion: ICMA allows it, the EU standard only in part."""

    share: float | None = Field(description="Per cent of the allocated proceeds; null when the report names such costs but not their part.")
    note: str | None = Field(default=None, description="How ARP got the share where the page does not print it.")
    document: str
    document_url: str | None = None
    page: int
    quote: str


class CriteriaProfile(BaseModel):
    european_label: bool = Field(description="The bond is a European Green Bond; without the label the EU criteria are only a comparison.")
    criteria: list[Criterion]
    operating_costs: OperatingCosts | None = Field(default=None, description="Null when no report read says anything about it.")
    uses: list[UseInScope] = Field(default=[], description="What the proceeds pay for, against the text of both standards.")


def profile(pools: list[tuple[Relation, Pool]], issue_year: int | None, year: int, eur_per_unit: dict[str, float]) -> CriteriaProfile:
    """`year`: the one the bond is looked at in. A bond of that year or the one before can still be without a report."""
    covering = next((pool for relation, pool in pools if relation == "covers" and pool.report_state == "read"), None)
    if covering is None:
        return CriteriaProfile(european_label=False, criteria=_without_report(pools, new=issue_year is not None and issue_year >= year - 1))
    said = {f.category: f for f in covering.figures if f.field == FIELD}
    label = "eu_factsheet" in said and said["eu_factsheet"].value_text == "met"
    impact = (said["impact"].value_text, None) if "impact" in said else _impact(covering, label, eur_per_unit)
    derived = _derived(covering, impact, label, reviewed="review_after" in said)
    taxonomy = said.get("eu_taxonomy")
    # At 85 % aligned the criterion is met, but nobody knows which uses are the other 15 %.
    aligned = taxonomy is not None and taxonomy.value_text == "met" and (taxonomy.value is None or taxonomy.value >= 100)
    proceeds = [f for f in covering.figures if f.field == "use_of_proceeds"]
    uses = uses_in_scope(proceeds, aligned, stated_goals(covering), covering.allocated_share, rejected_part(covering, "use_of_proceeds", proceeds))
    return CriteriaProfile(european_label=label, uses=uses, operating_costs=_operating_costs(covering), criteria=[
        _stated(key, said[key]) if key in said else _criterion(key, *derived.get(key, ("not_verifiable", "The documents read do not say it"))) for key in NAMES])


def _operating_costs(pool: Pool) -> OperatingCosts | None:
    stated = next((f for f in pool.figures if f.field == OPERATING), None)
    return stated and OperatingCosts(
        share=stated.value, note=stated.label, document=stated.document, document_url=stated.document_url, page=stated.page, quote=stated.quote)


def _without_report(pools: list[tuple[Relation, Pool]], new: bool) -> list[Criterion]:
    blocked = any(pool.report_state == "not_accessible" for _, pool in pools)
    note = "The report could not be loaded" if blocked else "No report covers this bond yet"
    waiting = new and not blocked
    return [_criterion(key, "not_due" if waiting and key in ("allocation_report", "impact", "eu_report", "eu_impact") else "not_verifiable", note) for key in NAMES]


def _derived(pool: Pool, impact: Found, label: bool, reviewed: bool) -> dict[str, Found]:
    """The criteria that follow from the figures of the report."""
    if label:
        return {"use_of_proceeds": _uses(pool), "allocation_report": ("met", None), "impact": impact, "eu_impact": impact, "eu_report": ("met", None) if reviewed else ("partly", "No review found")}
    other = "Reported, but not in the EU format"
    return {
        "use_of_proceeds": _uses(pool), "allocation_report": ("met", None), "impact": impact,
        "eu_factsheet": ("not_met", "No European label"), "eu_report": ("partly", other if reviewed else f"{other}; no review found"),
        "eu_impact": ("partly", other) if impact[0] in ("met", "partly") else ("not_met", impact[1])}


def _uses(pool: Pool) -> Found:
    uses = uses_of(pool)
    allocated = sum(part for name, part in uses.items() if name != NOT_ALLOCATED)
    if not allocated:
        return "not_verifiable", "The report does not split the proceeds by use"
    outside = uses.get("Other", 0) / allocated
    if outside <= MOST_OUTSIDE:
        return "met", None
    return ("partly" if outside < 1 else "not_verifiable"), f"{outside:.0%} of the allocated proceeds go to uses ARP could not match to an ICMA category"


def _impact(pool: Pool, label: bool, eur_per_unit: dict[str, float]) -> Found:
    effects = [f for f in pool.figures if f.field not in NO_IMPACT and f.value]
    left_out = not_counted(pool, Rules(), eur_per_unit)
    if any(f.field in MEASURES and f.ref not in left_out for f in effects):
        return "met", None
    if any(f.field in MEASURES for f in effects):
        return "partly", "Figures are reported, but they cannot be counted for the bond"
    if effects:
        return "met", "In other figures than avoided CO₂ or energy"
    if label and pool.allocated_share < 1:
        return "not_due", "Due once all proceeds are allocated"
    return "not_met", "The report read gives no effect in figures"


def _percent(value: float | None) -> bool:
    return value is not None and 0 <= value <= 100


def _stated(key: str, statement: Figure) -> Criterion:
    note = "Only a part of it is described" if statement.value_text == "partly" and key != "eu_taxonomy" else None
    if key == "eu_taxonomy" and not _percent(statement.value) and (statement.value is not None or statement.value_text == "partly"):
        note = NO_PERCENT
    elif key == "eu_taxonomy" and statement.value is not None:
        whole = statement.value_text == "met" or statement.value < LEAST_ALIGNED
        note = f"{statement.value:g} % according to the document" if whole else "Not every part of the taxonomy test is confirmed"
    return _criterion(key, statement.value_text, note).model_copy(update={
        "said_by": statement.label, "document": statement.document, "document_url": statement.document_url, "page": statement.page, "quote": statement.quote})


def _criterion(key: str, status: Status | str | None, note: str | None = None) -> Criterion:
    standard, name = NAMES[key]
    return Criterion(key=key, standard=standard, name=name, status=status, note=note)
