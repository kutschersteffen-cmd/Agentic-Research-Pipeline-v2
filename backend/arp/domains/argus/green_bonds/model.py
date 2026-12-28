"""The typed values Green Bonds calculates with: positions of a dated list, pools a report speaks about, their figures."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DocumentKind = Literal["report", "framework", "review", "annual_report", "other"]
Level = Literal["bond", "issue_year", "portfolio"]
ReportState = Literal["read", "not_accessible", "not_found"]
Relation = Literal["covers", "older_bond"]
Measure = Literal["ghg_avoided", "re_capacity", "re_generation", "energy_savings"]
DerivedKind = Literal["average", "upper_limit", "enabled"]
EnvironmentalGoal = Literal["climate", "adaptation", "water", "circular_economy", "pollution", "biodiversity"]
GoalMeasure = Literal["material_reused", "waste_treated", "water_saved", "wastewater_treated", "drinking_water", "land_managed"]
ImpactStage = Literal["realised", "modelled", "expected", "open"]
GoalFigureKind = Literal["counted", "average", "upper_limit"]
BondState = Literal["counted", "other_goal", "not_usable", "not_reported", "older_bond_only", "not_accessible", "not_found", "not_read"]

MEASURES: tuple[Measure, ...] = ("ghg_avoided", "re_capacity", "re_generation", "energy_savings")


class Figure(BaseModel):
    """The current version of one reported figure."""

    figure_id: int
    ref: str
    version: int
    field: str
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    currency: str | None = None
    year: int | None = None
    yearly: bool | None = None
    timing: str | None = None
    label: str | None = None
    category: str | None = None
    region: str | None = None
    whole_project: bool | None = Field(default=None, description="The figure covers the whole project, not only the financed part; null when the report does not say.")
    financing_share: float | None = None
    allocated_amount: float | None = None
    reference_amount: float | None = Field(default=None, description="The amount the report relates its figures to.")
    reference_currency: str | None = None
    left_out: str | None = Field(default=None, description="Why the figure must not be counted.")
    document: str
    document_url: str | None = None
    page: int
    quote: str
    confirmed_by: str | None = Field(default=None, description="Who compared this version of the figure with the page of the report.")
    second_look: str | None = Field(default=None, description="What the search of the report found about a figure that does not fit.")

    def applied_share(self) -> float:
        """The part of the printed figure that is financed: a figure that already is the financed part is never reduced again."""
        return 1 if self.whole_project is False or self.financing_share is None else self.financing_share


class Pool(BaseModel):
    pool_id: str
    name: str
    level: Level
    report_state: ReportState
    allocated_share: float = Field(default=1.0, description="Part of the proceeds that is allocated; the amounts of the figures are then the allocated ones.")
    issued: dict[str, float] = Field(default_factory=dict, description="Currency -> nominal of the bonds the report covers, as far as ARP knows them.")
    figures: list[Figure] = []
    rejected: dict[str, dict[str, float]] = Field(default_factory=dict, description="Field -> unit -> what a person took out of the uses or regions. It stays a part of the whole, as not stated.")


class BondPool(BaseModel):
    pool_id: str
    relation: Relation


class Position(BaseModel):
    """One bond of a dated list."""

    security_id: str
    isin: str | None
    name: str
    issuer: str | None
    currency: str
    nominal: float
    market_value_eur: float
    issue_size: float | None = None
    pools: list[BondPool] = []


class Rules(BaseModel):
    """The rules a result was made with. They are saved with it."""

    count_older_bonds: bool = Field(default=False, description="Whether a report of an older bond counts for a newer bond of the same framework.")
    highest_avoided_per_million: float = Field(default=3000, description="Tonnes per year and EUR 1 million allocated above which a figure is not believed.")
    highest_avoided_per_million_buildings: float = Field(default=500, description="The same limit for buildings, which save far less per euro: it notices a unit read a thousand times too large.")
    goals: bool = Field(default=False, description="Whether each use has an environmental goal and other goals than climate have lines of their own. False where a result was saved before this rule.")
    stages: bool = Field(default=False, description="Whether the result says how much of the avoided CO2 has happened. False where it was saved before that.")
    at_most_all: bool = Field(default=False, description="Whether the bonds of a report together get at most all of a figure. False where a result was saved before this rule.")


class CalculationInput(BaseModel):
    """Everything a result is made from."""

    portfolio_id: str
    portfolio: str
    as_of_date: str
    volume_eur: float
    eur_per_unit: dict[str, float]
    positions: list[Position]
    pools: dict[str, Pool]
    rules: Rules = Rules()
    report_dates: dict[str, str] = Field(default={}, description="Document -> its date when the result was saved; for the reports, not the calculation.")


class MeasureOfBond(BaseModel):
    amount: float
    covered_low: float = Field(description="Part of the proceeds the figure is stated for; what the report leaves open counts as not covered.")
    covered_high: float
    confirmed: float = Field(default=0, description="Part of the amount whose figures a person compared with the report.")


class BondResult(BaseModel):
    security_id: str
    isin: str | None
    name: str
    issuer: str | None
    currency: str
    nominal: float
    market_value_eur: float
    share_of_volume: float
    state: BondState
    level: Level | None = None
    pool_id: str | None = Field(default=None, description="The report the measures come from.")
    doubtful: int = Field(default=0, description="Counted figures that do not fit together and that nobody has confirmed yet.")
    share_open: float = Field(default=0, description="Tonnes a year of avoided CO2 whose report does not say that they are the financed part.")
    measures: dict[Measure, MeasureOfBond] = {}
    list_doubt: str | None = Field(default=None, description="What cannot be right about the line of the list.")
    uses: dict[str, float] = {}
    regions: dict[str, float] = {}
    goals: dict[EnvironmentalGoal, float] = Field(default={}, description="Part of the proceeds for each goal; a use without a clear goal is in none.")
    main_goal: EnvironmentalGoal | None = Field(default=None, description="The goal at least half of the allocated proceeds serve.")


class Total(BaseModel):
    amount: float
    per_million: float = Field(description="Per EUR 1 million of the whole portfolio, bonds without a figure included.")
    bonds: int
    covered_low: float
    covered_high: float
    confirmed: float = Field(default=0, description="Part of the amount whose figures a person compared with the report.")


class LevelTotal(BaseModel):
    level: Level
    bonds: int
    avoided: float


class StateCount(BaseModel):
    state: BondState
    bonds: int
    share_of_volume: float


class DerivedFigure(BaseModel):
    """Avoided CO2 a year beside the total: an average over the years of a period, an upper limit where the report does not say
    which part of the projects is financed, or CO2 that others avoid whom the projects connect."""

    kind: DerivedKind
    share_known: bool = Field(description="False: the whole projects are taken, so the amount is an upper limit.")
    security_id: str
    bond: str
    ref: str
    label: str | None
    stated: float = Field(description="As the report gives it, for its whole period.")
    years: float = Field(description="The years of the printed period; 1 for a yearly figure.")
    yearly: float
    amount: float = Field(description="Tonnes a year for the nominal held.")
    document: str
    page: int


class GoalFigure(BaseModel):
    """What a report measures for another goal than CO2, for the nominal held. Never converted into CO2, never added across measures."""

    measure: GoalMeasure
    kind: GoalFigureKind = Field(description="`average`: a sum for several years, divided by them. `upper_limit`: the financed part is not stated.")
    security_id: str
    bond: str
    ref: str
    label: str | None
    stated: float = Field(description="As the report gives it, for its whole period.")
    years: float = Field(description="The years of the printed period; 1 for a yearly figure and for land.")
    amount: float = Field(description="For the nominal held: a year, or for land the area.")
    document: str
    page: int


class StagePart(BaseModel):
    """Whether the quantity behind an avoided CO2 figure, or behind a part of it, is real."""

    stage: ImpactStage = Field(description="`realised`: running and measured. `modelled`: running, the quantity is estimated. `expected`: not running yet or a forecast. `open`: mixed or not stated.")
    part: float = Field(description="Of the figure; 1 where the report does not split it.")
    why: str | None
    document: str
    page: int
    quote: str


class StageLine(StagePart):
    security_id: str
    bond: str
    ref: str
    label: str | None
    amount: float = Field(description="Tonnes a year for the nominal held. All lines together are the total.")


class GoalShare(BaseModel):
    goal: EnvironmentalGoal
    share_of_volume: float
    bonds: int = Field(description="Bonds with any part of their proceeds for the goal.")
    main_goal_of: int = Field(description="Bonds with at least half of their allocated proceeds for the goal.")


class PortfolioPart(BaseModel):
    name: str
    share_of_volume: float


class ImpactResult(BaseModel):
    """What a portfolio's green bonds achieve on one date."""

    portfolio_id: str
    portfolio: str
    as_of_date: str
    volume_eur: float
    rules: Rules
    totals: dict[Measure, Total]
    by_level: list[LevelTotal]
    by_state: list[StateCount]
    uses: list[PortfolioPart]
    regions: list[PortfolioPart]
    bonds: list[BondResult]
    derived: list[DerivedFigure] = Field(default=[], description="Avoided CO2 a year that is no plain yearly figure of the financed part; in no total.")
    goals: list[GoalShare] = Field(default=[], description="What the proceeds are for, the largest part first.")
    goal_figures: list[GoalFigure] = Field(default=[], description="What the reports measure for other goals than CO2.")
    stages: list[StageLine] = Field(default=[], description="The avoided CO2 of the total by whether it has happened.")
