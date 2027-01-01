from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from arp.schemas.common import CompanyRef, DocType
from arp.schemas.datapoints import FieldDefinition, ValueState


class GoldenSetCase(BaseModel):
    """One manually verified (evidence, correct answer) pair for a single
    extraction field. The fixture set as a whole is the regression harness
    the METHODOLOGY.md gap analysis calls for: run it against a new
    prompt/model before that change reaches a real batch, not after.

    `document_text` stands in for a company's full disclosure text --
    short and self-contained by design, so a human reviewer can actually
    read and verify every case (the same reasoning `docs/METHODOLOGY.md`
    gives for keeping the LLM's own context narrow).
    """

    case_id: str
    description: str = Field(description="What precision failure this case is designed to catch.")
    company_name: str
    field: FieldDefinition
    document_text: str
    doc_type: DocType = DocType.OTHER
    expected_value: str | float | bool | None
    value_tolerance: float = Field(
        default=0.01, description="Absolute tolerance for numeric comparisons; ignored for non-numeric values."
    )
    expect_not_disclosed: bool = Field(
        default=False, description="True when expected_value is intentionally None (a 'not disclosed' case)."
    )
    notes: str = ""


class GoldenSetCaseResult(BaseModel):
    case_id: str
    description: str
    passed: bool
    expected_value: str | float | bool | None
    actual_value: str | float | bool | None
    confidence: float
    grounded: bool
    needs_review: bool
    extractor_model: str | None = None
    verifier_model: str | None = None
    detail: str = ""


class GoldenSetReport(BaseModel):
    total: int
    passed: int
    failed_case_ids: list[str] = Field(default_factory=list)
    results: list[GoldenSetCaseResult] = Field(default_factory=list)
    run_at: str = ""
    extractor_model: str | None = None
    verifier_model: str | None = None
    extractor_input_tokens: int = 0  # summed over the cases' extractor calls (evidence-gate spec: --gate on vs off)

    @property
    def all_passed(self) -> bool:
        return self.passed == self.total


class ExpectedValue(BaseModel):
    field_id: str
    period_end: str | None = Field(default=None, description="None matches the field's latest-period row.")
    value: str | float | bool | None = None
    value_state: ValueState

    @model_validator(mode="after")
    def _found_needs_value(self) -> ExpectedValue:
        if self.value_state == ValueState.FOUND and self.value is None:
            raise ValueError(f"{self.field_id}: value_state=found needs a value")
        return self


class RecordGoldenCase(BaseModel):
    """A company with hand-checked answers for a whole schema. Its documents live in
    `<documents_dir>/<company_id>/`."""

    case_id: str
    company: CompanyRef
    expected: list[ExpectedValue]


class PrecisionReport(BaseModel):
    schema_id: str
    total: int
    auto_accepted: int
    auto_accepted_correct: int
    precision: float | None = Field(description="Correct share of auto-accepted rows; None when none were auto-accepted.")
    review_rate: float
    coverage: float
    wrong_auto_accepted: list[dict] = Field(default_factory=list)


_BUNDLED_CASES_PATH = Path(__file__).resolve().parents[1] / "golden_set" / "data" / "extraction_cases.json"
_LONG_CASES_PATH = Path(__file__).resolve().parents[1] / "golden_set" / "data" / "long_cases.json"


def load_cases(path: Path | None = None, long: bool = False) -> list[GoldenSetCase]:
    """Loads the bundled golden set by default, or a user-supplied JSON array of GoldenSetCase objects."""
    import json

    raw = json.loads((path or (_LONG_CASES_PATH if long else _BUNDLED_CASES_PATH)).read_text())
    return [GoldenSetCase.model_validate(c) for c in raw]


class TaggedField(BaseModel):
    """One field of one company compared with the filer's own tagged value."""

    company_id: str
    field_id: str
    period_end: str
    outcome: Literal["right", "wrong", "missed"]
    expected: float
    expected_unit: str
    actual: str | float | bool | None = Field(default=None, description="The read value after its scale word; None when missed.")
    actual_unit: str | None = None
    page: int | None = None
    other_periods: str | None = Field(default=None, description="A missed value: what was read for other or unclear periods.")


class FactCase(BaseModel):
    """One hand-checked fact about an object; the company's documents live in `<documents_dir>/<company_id>/`."""

    company: CompanyRef
    field_id: str
    year: int | None = Field(default=None, description="The year the row's period ends in; None: any.")
    distinguish: dict[str, str] = Field(default_factory=dict, description="The answers the row must have, e.g. {'net': 'gross'}.")
    value: str | float | bool
    unit: str | None = Field(default=None, description="As a report prints it, with a scale word: 'Mt CO2', 'USD million'.")


class FactCaseResult(BaseModel):
    company_id: str
    field_id: str
    year: int | None
    distinguish: dict[str, str]
    expected: str
    found: bool
    read: list[str] = Field(default_factory=list, description="A fact not found: what the field's rows of that year say.")


class FactCompany(BaseModel):
    company_id: str
    cost_usd: float = Field(default=0.0, description="Of the model calls made now; answers from the model cache cost nothing.")
    rows: int = Field(default=0, description="Rows with a value.")
    error: str | None = Field(default=None, description="Why reading this company failed; its cases count as not found.")


class FactReport(BaseModel):
    schema_id: str
    extractor_model: str
    verifier_model: str
    found: int
    total: int
    rows: int
    grounded: float | None = Field(description="Share of the rows with a value whose quote was found; None without rows.")
    confirmed: float | None = Field(description="Share of the rows with a value that both readings have; None without rows.")
    companies: list[FactCompany]
    cases: list[FactCaseResult]


class TaggedCompany(BaseModel):
    company_id: str
    cost_usd: float = Field(default=0.0, description="Of the model calls made now; answers from the model cache cost nothing.")
    error: str | None = Field(default=None, description="Why reading this company failed; none of its fields are scored.")
    skipped: Literal["no documents", "no tagged facts"] | None = None


class TaggedReport(BaseModel):
    schema_id: str
    reading: Literal["passages", "pages", "checked"] = "passages"
    extractor_model: str
    verifier_model: str
    right: int
    wrong: int
    missed: int
    precision: float | None = Field(description="right / (right + wrong); None when nothing was read.")
    coverage: float | None = Field(description="(right + wrong) / scored; None when nothing was scored.")
    error_upper_bound: float | None = Field(description="Upper end of the 95 % Wilson interval of wrong / (right + wrong).")
    companies: list[TaggedCompany]
    fields: list[TaggedField]
