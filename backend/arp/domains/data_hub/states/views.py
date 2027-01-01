"""What the Data Hub's routes answer (spec `data-hub`, slice 2). Only shapes: the figures are computed next door."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FeedName = Literal["holdings", "index", "security_master", "esg", "news", "dataset"]
FileFeed = Literal["holdings", "index", "security_master", "esg"]
StateStatus = Literal["collecting", "waiting", "scheduled", "applying", "failed", "in_use", "earlier"]
LoadStatus = Literal["new", "waiting", "in_use", "earlier", "undone", "replaced", "rejected"]
PointKind = Literal["missing_holdings", "unmatched", "sum_off", "listed_twice", "no_esg", "esg_jump"]
PositionChange = Literal["new", "sold", "changed"]


# --- loads ---


class HubLoad(BaseModel):
    load_id: str
    state_id: str | None  # None: rejected, or loaded before the Data Hub kept states
    feed: FeedName
    source_id: str
    name: str
    as_of: str | None
    file_name: str | None
    rows: int
    status: LoadStatus
    loaded_by: str | None
    loaded_at: str
    detail: str = ""  # why a rejected load was refused


class HubLoads(BaseModel):
    loads: list[HubLoad]


class SheetColumn(BaseModel):
    header: str
    example: str
    field: str | None
    known: bool  # recognised without asking


class LoadError(BaseModel):
    row: int | None  # None: the whole file
    column: str | None
    value: str | None
    message: str
    fix: str | None


class SameSlot(BaseModel):
    """The load that already holds the slot."""

    by: str | None
    at: str
    rows: int


class WeightChange(BaseModel):
    name: str
    before_pct: float | None
    now_pct: float | None


class LoadPart(BaseModel):
    """One portfolio, index or source of a file."""

    source_id: str
    name: str
    rows: int
    value_eur: float | None
    value_before: float | None
    sum_pct: float | None
    unmatched: int
    same_slot: SameSlot | None
    changes: list[WeightChange]


class MasterChange(BaseModel):
    issuer_id: str
    name: str
    kind: Literal["new", "changed", "gone"]
    held_in: list[str]


class MasterCheck(BaseModel):
    companies: int
    new: int
    changed: int
    gone: int
    gone_held: int
    rows: list[MasterChange]  # the first 200
    conflicts: list[str]  # issuers whose identifiers belong to two companies: a release leaves them as they are


class EsgJump(BaseModel):
    company_id: str
    name: str
    field_id: str
    field: str
    unit: str
    before: float
    now: float
    keep: bool | None = None  # None: nobody decided yet


class LoadCheck(BaseModel):
    needs_columns: bool
    columns: list[SheetColumn]
    errors: list[LoadError]
    parts: list[LoadPart]
    master: MasterCheck | None
    jumps: list[EsgJump]
    left_out: int


class HubLoadDetail(HubLoad):
    parts: list[LoadPart]
    jumps: list[EsgJump]


# --- the state ---


class ReturnNote(BaseModel):
    by: str
    at: str
    reason: str


class StateCounts(BaseModel):
    portfolios: int
    positions: int
    companies: int
    esg_companies: int
    accepted: int


class HubState(BaseModel):
    state_id: str  # `start`: the data stored before the first release
    name: str
    as_of: str | None
    status: StateStatus
    prepared_by: str | None
    sent_at: str | None
    sent_note: str | None
    effective_on: str | None
    released_by: str | None
    released_at: str | None
    returned: ReturnNote | None
    going_back: ReturnNote | None  # someone asked to go back; an approver decides
    error: str | None
    counts: StateCounts
    loads: list[HubLoad]


class HubStates(BaseModel):
    states: list[HubState]


class HubStep(BaseModel):
    status: Literal["done", "now", "later"]
    text: str


class HubSteps(BaseModel):
    load: HubStep
    match: HubStep
    check: HubStep
    release: HubStep


class HubFeed(BaseModel):
    feed: FeedName
    name: str
    detail: str
    in_use_as_of: str | None
    new_as_of: str | None
    needed_as_of: str | None
    status: Literal["failed", "behind", "new", "waiting", "current", "empty"]
    status_text: str
    channel: Literal["file", "api", "argus"]
    can_pull: bool


class PointFact(BaseModel):
    label: str
    value: str


class HubPoint(BaseModel):
    point_id: str
    kind: PointKind
    title: str
    detail: str
    feed: FeedName
    effect: Literal["stops", "decide"]
    weight_pct: float | None
    facts: list[PointFact]


class CompanyWithoutEsg(BaseModel):
    company_id: str | None  # None: an issuer the registry does not know yet
    name: str
    portfolios: list[str]
    weight_pct: float  # in the portfolio that holds the most of it
    simulated: bool  # it has simulated values only


class CompaniesWithoutEsg(BaseModel):
    companies: list[CompanyWithoutEsg]


class AcceptedPoint(HubPoint):
    reason: str
    by: str
    at: str
    valid: Literal["state", "standing"]
    limit_pct: float | None


class ExpectedData(BaseModel):
    feed: FeedName
    title: str
    as_of: str  # the month end the data is for


class HubOverview(BaseModel):
    in_use: HubState | None
    new: HubState | None
    waiting: HubState | None
    steps: HubSteps
    feeds: list[HubFeed]
    points: list[HubPoint]
    accepted: list[AcceptedPoint]
    coming_up: list[ExpectedData]


# --- compare ---


class BeforeNow(BaseModel):
    before: int
    now: int


class PortfolioChange(BaseModel):
    id: str
    name: str
    as_of_before: str | None
    as_of: str | None
    value_before: float | None
    value: float | None
    change_pct: float | None


class PositionCounts(BaseModel):
    new: int
    sold: int
    changed: int


class ReleaseCheck(BaseModel):
    text: str
    ok: bool
    detail: str


class StateComparison(BaseModel):
    positions: BeforeNow
    companies: BeforeNow
    esg_companies: BeforeNow
    accepted: list[AcceptedPoint]
    undecided: list[HubPoint]
    portfolios: list[PortfolioChange]
    position_counts: PositionCounts
    checks: list[ReleaseCheck]


class ChangedPosition(BaseModel):
    company: str
    portfolio: str
    before_pct: float | None
    now_pct: float | None
    kind: PositionChange


class ChangedPositions(BaseModel):
    total: int
    rows: list[ChangedPosition]


class LargestHolding(BaseModel):
    company: str
    weight_pct: float
    value_eur: float


class PortfolioFigures(BaseModel):
    as_of: str | None
    value_eur: float
    positions: int
    largest: list[LargestHolding]


class StatePortfolio(PortfolioFigures):
    portfolio_id: str
    name: str
    before: PortfolioFigures | None = None
    """What it replaces, with the companies that are among the largest in either; none for a portfolio that is new or stays as it is."""


# --- Argus datasets ---


class ReceivedDataset(BaseModel):
    project_id: str
    project: str
    addon_id: str | None
    year: int
    in_use: int | None  # the version released, None before a release
    newest: int  # the newest version the project handed over
    approved: int
    not_disclosed: int
    open: int
    companies: int
    unknown_companies: int


class ReceivedDatasets(BaseModel):
    datasets: list[ReceivedDataset]


class ReleasedValue(BaseModel):
    project_id: str
    project: str
    version: int
    company_id: str
    company: str
    field_id: str
    field: str
    value: int | float | str | bool | None
    unit: str | None
    year: int
    status: str
    page: int | None
    quote: str | None
    run_id: str
    item_key: str
    item: str | None = None  # one of several rows of the field: its object or segment
    basis: str | None = None


class ReleasedValues(BaseModel):
    values: list[ReleasedValue]


# --- what a person sends ---


class AcceptPoints(BaseModel):
    point_ids: list[str] = Field(min_length=1)
    reason: str
    valid: Literal["state", "standing"] = "state"
    limit_pct: float | None = Field(None, gt=0, le=0.5)


class ReopenPoint(BaseModel):
    point_id: str


class JumpDecision(BaseModel):
    company_id: str
    field_id: str
    keep: bool


class SendState(BaseModel):
    note: str | None = None
    effective_on: str | None = None


class StateReason(BaseModel):
    reason: str


class TakeDataset(BaseModel):
    project_id: str
    version: int
