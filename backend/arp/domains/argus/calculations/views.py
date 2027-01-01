"""What the calculations API sends and takes (spec calculation-workbench, "API")."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_serializer, model_validator

from arp.domains.argus.calculations.model import Origin
from arp.domains.argus.calculations.shares import LEAVE_OUT, NO_SEGMENT, NOT_ASSIGNED
from arp.schemas.object_types import DISTINGUISH

MAX_ACCEPTED = 20
OBJECT_NAME_MAX = 200
OWN_TEXT_MAX = 300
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
    figures: dict[str, str] | None = Field(
        default=None, description="For fields with one value per object: the answer to read per key (`level`, `net`, `gas`, `s2`, …). Without an entry `level` is `group`, `net` is `gross`.")
    objects: dict[str, Annotated[str, StringConstraints(min_length=1, max_length=OBJECT_NAME_MAX)]] | None = Field(
        default=None, description="Object type id -> the name of the object to read for every company.")

    @field_validator("figures")
    @classmethod
    def _known_figures(cls, figures: dict[str, str] | None) -> dict[str, str] | None:
        for key, answer in (figures or {}).items():
            if key == "per" or key not in DISTINGUISH:
                raise ValueError(f"“{key}” is no figure to choose.")
            if answer not in DISTINGUISH[key]:
                raise ValueError(f"“{answer}” is no answer for {key}.")
        return figures or None

    @field_validator("objects")
    @classmethod
    def _some_objects(cls, objects: dict[str, str] | None) -> dict[str, str] | None:
        return {k: v.strip() for k, v in objects.items()} if objects else None

    @model_serializer(mode="wrap")
    def _omit_unset_keys(self, handler):
        out = handler(self)  # a body without figures and objects stays as it was before they existed
        return {k: v for k, v in out.items() if v is not None or k not in ("figures", "objects")}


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
    document: str | None = Field(default=None, description="The document the value was read from; only in an answer for one company.")
    page: int | None = Field(default=None, description="Its page; only in an answer for one company.")
    object: str | None = Field(default=None, description="A row of an object: its name as printed.")
    answers: dict[str, str] = Field(default_factory=dict, description="The answers (key -> answer) the row states.")
    assumed: dict[str, str] = Field(default_factory=dict, description="`{\"net\": \"gross\"}` when a row without an answer was read as gross.")


class ObjectView(BaseModel):
    type_id: str
    name: str = Field(description="The object type's name.")
    options: list[str] = Field(description="The objects with a row left after the answers, by name.")
    chosen: str | None = Field(description="The object read; null when none was.")


class ShareView(BaseModel):
    name: str
    share: float


class LookedUpView(BaseModel):
    table: str
    version: int
    key: str | None
    value: float | str
    unit: str | None
    source: str


class ResultView(BaseModel):
    company_id: str
    year: int
    state: Literal["refused", "missing", "check", "waiting", "calculated"]
    value: bool | float | str | None
    unit: str | None
    parts: list[ShareView] | None
    reason: str | None
    way: int | None
    worked: str | None
    inputs: list[InputView]
    objects: list[ObjectView] = Field(default_factory=list, description="For each object type the way reads: the options and the object read.")
    tables: list[LookedUpView] = Field(default_factory=list, description="The rows of reference tables the result was made with.")
    printed: float | str | bool | None
    printed_unit: str | None = Field(default=None, description="The printed value's own unit when it could not be converted to `unit`; else null, and it is in `unit`.")
    gap: float | None
    case_id: str | None = None
    open_case: str | None = None
    released_value: bool | float | str | None = None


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


class DecideSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rev: int
    take: bool = Field(description="True: the suggestion becomes the draft. False: it is discarded.")


class CasePick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    item_key: str


class CaseInput(BaseModel):
    """What a case does with one input: exactly one of `pick`, `own` (with `source`) and `leave_out`."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    pick: CasePick | None = Field(default=None, description="Another stored value of the company for this field and year.")
    own: bool | float | Annotated[str, StringConstraints(min_length=1, max_length=OWN_TEXT_MAX)] | None = Field(
        default=None, description="A number in the field's unit, a yes or no, a text, or a full date such as `2030-12-31`, as the field's type says.")
    source: str | None = Field(default=None, min_length=1, max_length=300, description="Where the own value comes from; 1 to 300 characters.")
    leave_out: Literal[True] | None = Field(default=None, description="Makes the input missing.")

    @model_validator(mode="after")
    def _one_way(self) -> CaseInput:
        if sum(x is not None for x in (self.pick, self.own, self.leave_out)) != 1:
            raise ValueError("An input is taken from another value, has an own value, or is left out: choose one.")
        if (self.own is None) != (self.source is None):
            raise ValueError("An own value needs a source, and only an own value has one.")
        return self


class CaseBody(BaseModel):
    """What a case changes. `values` is keyed by field id, or `<field id>@<year>` for an input of another year."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    values: dict[str, CaseInput] | None = None
    parts: dict[str, str] | None = Field(default=None, description="Part name -> a choice of the group list, `Not assigned` or `Leave out`.")
    formula: str | None = Field(default=None, description="A formula for this company only, in place of all ways.")
    objects: dict[str, Annotated[str, StringConstraints(min_length=1, max_length=OBJECT_NAME_MAX)]] | None = Field(
        default=None, description="Object type id -> the object to read for this company, in place of the calculation's.")
    accepted: list[Annotated[str, StringConstraints(max_length=500)]] | None = Field(
        default=None, max_length=MAX_ACCEPTED, description="The texts of the checks the analyst accepts: up to 20 of up to 500 characters. A single text counts as a list of one.")

    @field_validator("objects")
    @classmethod
    def _some_objects(cls, objects: dict[str, str] | None) -> dict[str, str] | None:
        return {k: v.strip() for k, v in objects.items()} if objects else None

    @field_validator("accepted", mode="before")
    @classmethod
    def _as_list(cls, accepted: object) -> object:
        """One text is a list of one, equal texts are one, and nothing accepted is not there."""
        if isinstance(accepted, str):
            accepted = [accepted]
        if isinstance(accepted, list):
            accepted = list(dict.fromkeys(a.strip() if isinstance(a, str) else a for a in accepted)) or None
        return accepted


class NewCase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    company_id: str
    year: int
    body: CaseBody
    reason: str = Field(min_length=1, max_length=500)


CaseDecision = Literal["approve", "reject", "withdraw", "end", "take", "discard"]


class DecideCase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: CaseDecision
    note: str | None = Field(default=None, max_length=500)


class CalculationCase(BaseModel):
    """Answered with `response_model_exclude_unset`: what `body` leaves unset is not in it."""

    case_id: str
    company_id: str
    year: int
    state: Literal["suggested", "proposed", "approved", "rejected", "withdrawn", "ended"]
    author: str
    reason: str
    body: CaseBody
    note: str | None
    decided_by: str | None
    result: ResultView | None = Field(description="What the case gives by itself; null when the calculation cannot be calculated now.")


class StoredValue(BaseModel):
    run_id: str
    item_key: str
    value: float | str | bool | None
    unit: str | None
    status: str
    basis: str | None
    object: str | None = Field(default=None, description="A row of an object: its name as printed.")
    answers: dict[str, str] = Field(default_factory=dict, description="The answers (key -> answer) the row states.")


class StoredValues(BaseModel):
    """What a company has stored for one input field and year, in any run, the value the project shows first."""

    field_id: str
    name: str
    year: int
    values: list[StoredValue]


class StoredValuesList(BaseModel):
    fields: list[StoredValues]


class CaseList(BaseModel):
    cases: list[CalculationCase]


class TryCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: str
    body: CaseBody


class TryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Body
    year: int
    case: TryCase | None = Field(default=None, description="Another formula, own values and parts for one company; stored nowhere.")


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
