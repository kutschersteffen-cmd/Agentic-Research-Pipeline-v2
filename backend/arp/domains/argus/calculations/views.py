"""What the calculations API sends and takes (spec calculation-workbench, "API")."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from arp.domains.argus.calculations.shares import LEAVE_OUT, NO_SEGMENT, NOT_ASSIGNED

Origin = Literal["read", "pick", "own", "left_out"]
STATES = ("refused", "missing", "check", "waiting", "calculated")


class CalculationRef(BaseModel):
    """What made a calculated value."""

    calculation_id: str
    version: int
    case_id: str | None = None


class GroupBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=60)
    choices: list[str] = Field(min_length=2, max_length=60)

    @field_validator("choices")
    @classmethod
    def _own_names(cls, choices: list[str]) -> list[str]:
        """A choice is told apart by its name, and three names are the step's own."""
        names = [c.strip() for c in choices]
        if "" in names:
            raise ValueError("A choice cannot be empty.")
        if len(set(names)) != len(names):
            raise ValueError("A choice appears twice.")
        taken = {n for n in names if n in (NOT_ASSIGNED, NO_SEGMENT, LEAVE_OUT)}
        if taken:
            raise ValueError(f"“{sorted(taken)[0]}” is a name the calculation uses itself.")
        return choices


class Body(BaseModel):
    """What a person writes: 1 to 5 ways as text, the scope the inputs must fit, and the group list that `shares` sorts the parts into."""

    model_config = ConfigDict(extra="forbid")

    ways: list[str] = Field(min_length=1, max_length=5)
    scope: str | None = Field(default=None, max_length=60)
    group: GroupBody | None = None


class InputView(BaseModel):
    field_id: str
    name: str
    year: int
    part: str | None
    value: float | str | bool | None
    unit: str | None
    status: str | None = Field(description="None when nothing was found.")
    origin: Origin
    run_id: str | None
    item_key: str | None


class ShareView(BaseModel):
    name: str
    share: float


class ResultView(BaseModel):
    company_id: str
    year: int
    state: Literal["refused", "missing", "check", "waiting", "calculated"]
    value: float | str | None
    unit: str | None
    parts: list[ShareView] | None
    reason: str | None
    way: int | None
    worked: str | None
    inputs: list[InputView]
    printed: float | str | bool | None
    printed_unit: str | None = Field(default=None, description="The printed value's own unit when it could not be converted to `unit`; else null, and it is in `unit`.")
    gap: float | None
    case_id: str | None = None
    open_case: str | None = None
    released_value: float | str | None = None


class Version(BaseModel):
    version: int
    body: Body
    released_by: str
    released_at: str


class InputCoverage(BaseModel):
    field_id: str
    name: str
    companies_with_value: int


class CalculationView(BaseModel):
    calculation_id: str
    rev: int
    name: str
    unit: str | None
    released: Body | None
    draft: Body | None
    suggestion: Body | None
    versions: list[Version]
    years: list[int]
    inputs: list[InputCoverage]


class Counts(BaseModel):
    refused: int = 0
    missing: int = 0
    check: int = 0
    waiting: int = 0
    calculated: int = 0


class CalculationLine(BaseModel):
    calculation_id: str
    field_id: str
    addon_id: str | None
    name: str
    unit: str | None
    released_version: int | None
    has_draft: bool
    has_suggestion: bool
    counts: Counts


class CalculationList(BaseModel):
    year: int | None
    last_run_at: str | None
    running: bool
    calculations: list[CalculationLine]


class NewCalculation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_id: str
    addon_id: str | None = None


class SaveDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rev: int
    body: Body | None = Field(description="None discards the draft.")


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rev: int


class TryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Body
    year: int
    case: None = Field(default=None, description="A case for one company comes with slice 4.")


class WayDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(description="What to calculate, in plain words; at most 1,000 characters.")


class WayDrafted(BaseModel):
    ways: list[str] = Field(description="One proposed way. It is only a proposal: nothing is stored.")


class WayError(BaseModel):
    message: str
    start: int
    end: int


class TryResult(BaseModel):
    errors: list[WayError | None]
    works_for: list[int]
    rows: list[ResultView]


class Results(BaseModel):
    year: int | None
    rows: list[ResultView]


class Queued(BaseModel):
    queued: bool
