"""What a collection of company risks keeps. Categories and companies are named by their place in the lists of the overview."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from arp.domains.rd_lab.company_risks.categories import Line
from arp.domains.rd_lab.company_risks.similarity import CoNaming, Similarity

# For models the API only answers with: a field with a default is always there.
ANSWER = ConfigDict(json_schema_serialization_defaults_required=True)


class RiskScope(BaseModel):
    """Whose annual reports are kept. ARP learns the wording of the categories from all stored reports in any case."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["all", "sector", "theme"] = "all"
    value: str = Field(default="", max_length=200, description="The sector, or the id of the theme.")

    @model_validator(mode="after")
    def _named(self) -> RiskScope:
        if (self.kind == "all") == bool(self.value):
            raise ValueError("name the sector or the theme; with all companies leave it empty")
        return self


class RiskRun(BaseModel):
    state: Literal["running", "failed"]
    started_by: str
    started_at: datetime
    step: str = ""
    error: str = ""


class RisksWork(BaseModel):
    """Where the work stands. `collection` is the finished one the screens show; a running one replaces it only when it is done."""

    model_config = ANSWER

    collection: str | None = None
    finished_at: datetime | None = None
    scope: RiskScope = Field(default_factory=RiskScope)
    losses_companies: int = Field(default=0, description="Companies behind the candidate category; with none there is nothing to decide.")
    run: RiskRun | None = None
    years_run: RiskRun | None = None


class RiskDecisions(BaseModel):
    """What people decided about the categories. It outlives every collection."""

    model_config = ANSWER

    names: dict[str, str] = Field(default_factory=dict)
    losses: Literal["open", "left_out", "added"] = "open"


class RiskCategory(BaseModel):
    key: str
    name: str
    area: str
    line: Line
    about: str


class Figures(BaseModel):
    """The last reported year in USD m, as the company told the SEC."""

    year: int
    revenue: float
    operating_income: float | None = None
    capex: float | None = None
    long_term_debt: float | None = None
    free_cash_flow: float | None = None


class RiskCompany(BaseModel):
    company_id: str
    name: str
    sector: str
    url: str
    names: list[int]  # the categories it names
    at: tuple[float, float]  # on the map of companies


class RisksOverview(BaseModel):
    categories: list[RiskCategory]
    areas: list[str]
    companies: list[RiskCompany]
    statements: int
    unread: int  # reports in which no statement was found
    uncertain: int
    nowhere: int
    nowhere_examples: list[str]
    losses: int  # statements of the candidate, and the companies that make them
    losses_companies: int
    wording: Similarity | None  # None when there are too few statements to compare
    naming: CoNaming | None


class RiskMention(BaseModel):
    company: int
    heading: str
    wordings: list[int]


class RiskWording(BaseModel):
    heading: str
    companies: int


class RiskMeasure(BaseModel):
    company: int
    quote: str


class RiskDetail(BaseModel):
    mentions: list[RiskMention]  # one per company
    wordings: list[RiskWording]
    measures: dict[str, list[RiskMeasure]]


class TariffAmount(BaseModel):
    company: int
    usd_m: float
    quote: str


class TariffReports(BaseModel):
    """What companies state about tariffs in US dollars, in their own words."""

    costs: list[TariffAmount]
    cash: list[RiskMeasure]  # tariffs paid, and refunds of them


class RiskMoved(BaseModel):
    company_id: str
    name: str
    heading: str
    url: str


class RiskTrend(BaseModel):
    counts: list[int]  # companies that name it, the oldest report first
    added: list[RiskMoved]
    dropped: list[RiskMoved]


class RiskYears(BaseModel):
    sector: str
    companies: int  # those whose three reports can be compared
    of: int
    repeated_pct: int
    risks: dict[str, RiskTrend]


Side = Literal["for", "against"]
Choice = Literal["research", "watch"]


class ThesisEvidence(BaseModel):
    side: Side
    company_id: str
    company: str
    url: str
    says: str
    quote: str


class RiskThesis(BaseModel):
    model_config = ANSWER

    id: str
    title: str
    verdict: Literal["supported", "partly", "contradicted"]
    why: str
    acts_on: str
    evidence: list[ThesisEvidence]
    choice: Choice | None = None
    decided_by: str | None = None
    folder_id: str | None = None


class RiskTheses(BaseModel):
    """The theses about one risk."""

    model_config = ANSWER

    theses: list[RiskThesis] = Field(default_factory=list)
    left_out: list[str] = Field(default_factory=list)
    model: str = ""
    run: RiskRun | None = None


Change = Annotated[float, Field(ge=-50, le=50, allow_inf_nan=False)]
