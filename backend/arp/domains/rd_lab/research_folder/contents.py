"""What each step of a research folder holds. The agent or a person writes every content but the calculation, which code writes."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from arp.core.valuation.company_value import ValueCompanyResponse
from arp.core.valuation.request import CompanyFigures, ValueCompanyRequest

Id = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,59}$")]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Text = Annotated[str, Field(min_length=1, max_length=4000)]


class _Content(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class GivenFigures(_Content):
    """A company's figures from the person who asks, for a company that files no 10-K."""

    company: Name
    figures: CompanyFigures
    source: Text = Field(description="Where the figures stand, e.g. annual report 2025, page 112.")


class Question(_Content):
    question: Text
    companies: list[Name] = Field(min_length=1, max_length=50)
    figures: list[GivenFigures] = Field(default_factory=list, max_length=50)
    plan: str = Field(default="", max_length=4000, description="Leave it empty and the agent writes it, with the searches.")
    searches: list[Name] = Field(default_factory=list, max_length=6)
    counter_searches: list[Name] = Field(default_factory=list, max_length=3, description="For the check: what would speak against it.")
    filing_words: list[Name] = Field(default_factory=list, max_length=8, description="What the agent looks up in a company's annual report.")


class Source(_Content):
    id: Id
    title: Name
    authors: str = Field(default="", max_length=500)
    year: int | None = Field(default=None, ge=1800, le=2100)
    url: str = Field(pattern=r"^https?://", max_length=1000)
    text: str = Field(min_length=1, max_length=400_000, description="The passages that were read. Quotes are checked against them.")
    abstract_only: bool = False
    why: str = Field(default="", max_length=1000, description="Why the study fits the question.")


class Sources(_Content):
    sources: list[Source] = Field(min_length=1, max_length=60)


class Finding(_Content):
    """One measured relationship from one source. Contradicting findings stay side by side."""

    id: Id
    source_id: Id
    cause: Name
    effect: Name
    direction: Literal["up", "down", "none", "mixed"]
    size: float | None = Field(default=None, description="Only a number that stands in the quote.")
    unit: str = Field(default="", max_length=60)
    method: Name
    period: str = Field(default="", max_length=60)
    region: str = Field(default="", max_length=100)
    quote: Annotated[str, Field(min_length=10, max_length=2000)]


class Findings(_Content):
    findings: list[Finding] = Field(min_length=1, max_length=300)
    left_out: list[str] = Field(default_factory=list, max_length=300, description="Findings of the agent that broke a rule, with the reason.")


class FilingExtract(_Content):
    """What the company's own annual report says about the question, word for word."""

    title: Name
    url: str = Field(pattern=r"^https?://", max_length=1000)
    text: str = Field(min_length=1, max_length=40_000, description="The passages the agent read. Quotes are checked against them.")
    quotes: list[Text] = Field(default_factory=list, max_length=10, description="The sentences the assumptions rest on.")


class CompanyCase(_Content):
    """One company's figures and effects. An effect marked `evidence` names the finding's id as its `source`."""

    company: Name
    valuation: ValueCompanyRequest
    notes: list[Text] = Field(default_factory=list, max_length=30, description="Where the figures come from and why these rates.")
    filing: FilingExtract | None = None


class Assumptions(_Content):
    cases: list[CompanyCase] = Field(min_length=1, max_length=50)


class CompanyResult(_Content):
    company: str
    answer: ValueCompanyResponse


class Calculation(_Content):
    results: list[CompanyResult]


class Recalculated(_Content):
    company: Name
    enterprise_value: float
    value_change: float


class CounterEvidence(_Content):
    claim: Text
    url: str = Field(pattern=r"^https?://", max_length=1000)


class Check(_Content):
    """Written by a second reader who got the brief, not the calculation."""

    checked_with: Name = Field(description="The model or person that checked.")
    companies: list[Recalculated] = Field(min_length=1, max_length=50)
    objections: list[Text] = Field(default_factory=list, max_length=50, description="What is wrong. One objection stops the folder.")
    remarks: list[Text] = Field(default_factory=list, max_length=50, description="What is thin but not wrong. It does not stop the folder.")
    counter_evidence: list[CounterEvidence] = Field(default_factory=list, max_length=50)


class Report(_Content):
    text: str = Field(min_length=1, max_length=60_000)
    limits: list[Text] = Field(min_length=1, max_length=30, description="Where the evidence is thin.")
