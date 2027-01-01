from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_serializer, model_validator
from pydantic.json_schema import SkipJsonSchema

from arp.core.rule_formula import FormulaField, Reason
from arp.schemas.common import Citation, DocType, ProvenanceInfo, new_id, now_iso
from arp.schemas.object_types import ObjectType, distinguish_problem
from arp.schemas.review import ReasonCode
from arp.schemas.rules import (
    ComputedFrom,
    ComputedRule,
    FieldRule,
    FormulaRule,
    LabelRule,
    SeriesRule,
    ThresholdRule,
    rule_inputs,
)


class FieldDataType(StrEnum):
    NUMBER = "number"
    CURRENCY_AMOUNT = "currency_amount"
    PERCENTAGE = "percentage"
    STRING = "string"
    BOOLEAN = "boolean"
    ENUM = "enum"
    DATE = "date"


class ValueState(StrEnum):
    FOUND = "found"
    ZERO = "zero"
    NOT_FOUND = "not_found"
    NOT_APPLICABLE = "not_applicable"


class FieldStatus(StrEnum):
    DRAFT = "draft"
    RELEASED = "released"
    RETIRED = "retired"


class CheckOutcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_APPLICABLE = "not_applicable"


class Severity(StrEnum):
    INFO = "info"
    WARN = "warn"
    BLOCK = "block"


class RouteKind(StrEnum):
    AUTO_ACCEPT = "auto_accept"
    REVIEW = "review"
    HOLD = "hold"


class RuleQuestionAnswer(BaseModel):
    """What the report says to a question a formula rule asks."""

    question: str
    answer: Literal["yes", "no"]
    quote: str
    page: int | None = None
    document: str = Field(description="The title of the document the quote stands in.")
    src: str | None = Field(default=None, description="The address of that document; none in an answer from before 2027.")


class CheckResult(BaseModel):
    check_id: str
    layer: int = Field(ge=1, le=5)
    outcome: CheckOutcome
    severity: Severity = Severity.INFO
    detail: str = ""
    threshold_ref: str | None = None
    reason: Reason | None = Field(default=None, description="Formula rules only: why the rule could not be checked.")
    answers: list[RuleQuestionAnswer] = Field(default=[], description="Formula rules only: the report's answers the rule was checked with.")
    citations: list[Citation] = Field(default=[], description="Critical review only: where the report shows that the value is wrong.")

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler):
        out = handler(self)
        if self.reason is None:
            out.pop("reason", None)
        if not self.answers:
            out.pop("answers", None)
        if not self.citations:
            out.pop("citations", None)
        return out


def is_blocking(r: CheckResult) -> bool:
    return r.outcome == CheckOutcome.FAIL and r.severity == Severity.BLOCK


def is_failing(r: CheckResult) -> bool:
    return r.outcome == CheckOutcome.FAIL and r.severity in (Severity.WARN, Severity.BLOCK)


class CheckConfig(BaseModel):
    min_value: float | None = None
    max_value: float | None = None
    non_negative: bool = False
    part_of: str | None = Field(default=None, description="field_id of the whole this field is part of.")
    sum_of: list[str] = Field(default_factory=list, description="This field equals the sum of these field_ids.")
    sum_tolerance: float = Field(default=0.01, description="Relative.")
    sum_partial: bool = Field(
        default=False, description="With `sum_of`: a missing part does not skip the check; it fails when the parts found exceed the total."
    )
    le_of: list[str] = Field(default_factory=list, description="field_ids this field must not exceed (same period and unit).")
    sum_target: float | None = Field(default=None, description="The `sum_of` parts plus this field add up to this (tolerance relative to it).")
    sum_target_field: str | None = Field(
        default=None, description="The `sum_of` parts plus this field equal this sibling's value (same period and unit)."
    )
    ratio_of: list[str] = Field(default_factory=list, description="Share fields only: [numerator, denominator] field_ids; the share must be within 1 point of their ratio.")
    prior_change_max: float | None = Field(default=0.5, description="Relative jump vs. prior value that warns.")
    cross_source_tolerance: float = Field(default=0.01, description="Relative difference vs. another source that warns.")
    unit_texts: dict[str, str] = Field(
        default_factory=dict, description="What a unit as printed means for this field, e.g. 'm' -> 'million', 't' -> 'tCO2e'; 'per year' -> '' for a yearly amount, '%' -> '%' for a number that may be a percentage."
    )
    stop_words: list[str] = Field(default_factory=list, description="A value printed beside one of these words waits for a person; the calibration agent learns them.")

    @model_serializer(mode="wrap")
    def _omit_empty_ratio(self, handler):
        # an unset ratio_of stays out of the dump, so stored field definitions keep their content hash
        out = handler(self)
        if not self.ratio_of:
            out.pop("ratio_of", None)
        if not self.sum_partial:
            out.pop("sum_partial", None)
        if not self.unit_texts:
            out.pop("unit_texts", None)
        if not self.stop_words:
            out.pop("stop_words", None)
        return out


class ApplicabilityRules(BaseModel):
    """A field applies only to companies matching every non-empty list; unknown company attributes never exclude."""

    sector_codes: list[str] = Field(default_factory=list, description="ISIC Rev.4 code prefixes, e.g. '10'..'33'.")
    countries: list[str] = Field(default_factory=list, description="ISO 3166-1 alpha-2 codes.")
    regimes: list[str] = Field(default_factory=list, description="Reporting regimes, e.g. 'CSRD', 'SEC'.")
    unknown_sector: Literal["include", "exclude"] = Field(
        default="include", description="`exclude`: a company with no ISIC or activity code gets `not_applicable`."
    )

    @model_serializer(mode="wrap")
    def _omit_default(self, handler):
        # an unset key stays out of the dump, so stored field definitions keep their content hash
        out = handler(self)
        if self.unknown_sector == "include":
            out.pop("unknown_sector", None)
        return out


class DocumentRouting(BaseModel):
    doc_types: list[DocType] = Field(default_factory=list, description="Document types in preference order.")
    sections: list[str] = Field(default_factory=list, description="Section-heading substrings, case-insensitive.")
    fallback: bool = True


class DerivedRule(BaseModel):
    """A boolean computed from other boolean fields by three-valued logic; never extracted."""

    all_of: list[str] = Field(default_factory=list, description="True when every one is True; False when any is False.")
    any_of: list[str] = Field(default_factory=list, description="True when any is True; False when all are False.")
    min_true: int | None = Field(default=None, description="At least this many of all_of + any_of are True.")

    @model_validator(mode="after")
    def _usable(self) -> DerivedRule:
        n = len({*self.all_of, *self.any_of})
        if not n:
            raise ValueError("a derived rule needs all_of or any_of")
        if self.min_true is not None and not 1 <= self.min_true <= n:
            raise ValueError(f"min_true must be between 1 and {n}")
        return self


WHOSE_WORDS = {
    "company": "the whole company, never one segment, country or site",
    "either": "the whole company or a part of it; copy the words that say which one into basis_text",
}
VALUE_KIND_WORDS = {
    "actual": "the actual value the company reached or spent, never a target or a plan",
    "base_year": "the value of the base year a target starts from",
    "target": "the target or planned value, never what was already reached",
    "change": "the change against an earlier value, never the level itself",
    "either": "the value as the report states it, whether reached, agreed or planned",
}


class SourceRef(BaseModel):
    """Where in a source document a field comes from (a field drafted from a standard, spec schema-from-document)."""

    document_id: str
    title: str
    page: int | None = Field(default=None, description="PDF page of the quote; None for DOCX and HTML.")
    quote: str


class FieldDefinition(BaseModel):
    field_id: str = Field(default_factory=lambda: new_id("fld"))
    name: str
    description: str = Field(description="Plain-language definition of exactly what this data point means.")
    data_type: FieldDataType
    unit: str | None = Field(
        default=None, description="Canonical unit every value of this field is converted to, e.g. 'tCO2e', 'USD millions', '%'."
    )
    extraction_instructions: str = Field(
        description="Explicit instructions to the extractor agent: where to look, how to disambiguate, edge cases."
    )
    allowed_values: list[str] | None = Field(default=None, description="Required if data_type == enum.")
    required: bool = True
    source_doc_types: list[DocType] = Field(
        default_factory=list, description="Preferred document types to search; empty = search all available."
    )
    seed_keywords: list[str] = Field(
        default_factory=list, description="Seed keywords driving evidence-chunk retrieval for this field."
    )
    graph_keywords: list[str] = Field(
        default_factory=list, description="The seed keywords that came from the theme graph (each is also in seed_keywords)."
    )
    exclusion_keywords: list[str] = Field(
        default_factory=list, description="A passage that contains one of these words or phrases is never read for this field."
    )
    search_queries: list[str] = Field(
        default_factory=list, description="Declarative multi-query strings fused via RRF during evidence retrieval."
    )
    esrs_refs: list[str] = Field(
        default_factory=list, description="Statutory ESRS / EU Taxonomy tags boosted during evidence retrieval."
    )
    indicator_kind: Literal["walk", "talk"] | None = Field(
        default=None, description="Walk (concrete verifiable action) vs Talk (target/approach) indicator classification."
    )
    version: int = 1
    effective_from: str | None = Field(default=None, description="ISO date the definition took effect.")
    status: FieldStatus = FieldStatus.DRAFT
    check_config: CheckConfig = Field(default_factory=CheckConfig)
    applicability_rules: ApplicabilityRules | None = None
    document_routing: DocumentRouting | None = None
    auto_accept_min: float = Field(default=0.9, ge=0.0, le=1.0)
    high_risk: bool = False
    xbrl_tags: list[str] = Field(
        default_factory=list, description="XBRL concepts, e.g. 'us-gaap:Revenues', tried in order before any model call."
    )
    derived_rule: DerivedRule | None = Field(
        default=None, description="Boolean fields only: computed from other fields by rule, with no model call."
    )
    rules: list[FieldRule] = Field(default_factory=list, description="Typed conditions on this field's extracted value.")
    during_extraction: list[str] = Field(
        default_factory=list,
        description="The keys of this field's rules (`rule_keys`) that already apply while it is extracted; the others apply afterwards.",
    )
    planned_field_id: str | None = Field(
        default=None, description="On an actual-figure field: the field_id of its planned sibling."
    )
    source_refs: list[SourceRef] = Field(
        default_factory=list, description="Where the field comes from in a source document (at most 5); empty for most fields."
    )
    computed_from: ComputedFrom | None = Field(
        default=None, description="Made from other fields of the schema by a formula, with no model call."
    )
    source_field_id: str | None = Field(
        default=None, description="The id this field had in the schema first copied (bundled or not); empty outside a project copy."
    )
    object_type: str | None = Field(
        default=None, description="The object type (`type_id`) of the schema this field describes; it then has one value per object."
    )
    group: str | None = Field(
        default=None, min_length=1, max_length=60,
        description="Fields with the same group belong together.",
    )
    whose: Literal["company", "part", "either"] | None = Field(
        default=None, description="Whose value it is; unset on a field of an object type, where the object says it.")
    part: str | None = Field(default=None, description="With `whose` part: the business, country or site, in words.")
    part_words: list[str] = Field(default_factory=list, description="With `whose` part: the words that name the part in a report.")
    value_kind: Literal["actual", "base_year", "target", "change", "either"] | None = Field(
        default=None, description="Which value a number is; everything planned is a target.")
    measured_against: str | None = Field(default=None, description="What a percentage, a change or a rate is measured against.")
    does_not_count: str | None = Field(default=None, description="What is easily taken for this value and is not it.")
    unit_as_printed: bool = Field(default=False, description="The unit differs from company to company, so the value keeps the printed one.")
    distinguish: dict[str, list[str]] = Field(
        default_factory=dict, description="What separates two values of the field for one object, with the allowed answers."
    )

    @property
    def model_instructions(self) -> str:
        """The extraction instructions as every model call reads them, with the meaning of the value and the words that rule a passage out."""
        lines = [self.extraction_instructions, *self._meaning()]
        if self.exclusion_keywords:
            lines.append(f"Never take the value from a sentence or table row that contains: {'; '.join(self.exclusion_keywords)}.")
        return "\n".join(lines)

    def _meaning(self) -> list[str]:
        """What the template says the value is, one line per entry that is filled."""
        whose = WHOSE_WORDS.get(self.whose or "")
        if self.whose == "part":
            named = f" (named as: {'; '.join(self.part_words)})" if self.part_words else ""
            whose = f"only {self.part or 'a part of the company'}{named}, never the total of the company"
        return [f"{label}: {text.rstrip('.')}." for label, text in (
            ("Whose value", whose), ("Which value", VALUE_KIND_WORDS.get(self.value_kind or "")),
            ("Measured against", self.measured_against), ("Does not count", self.does_not_count)) if text]

    @model_serializer(mode="wrap")
    def _omit_unset_keys(self, handler):
        # unset keys stay out of the dump, so stored field definitions keep their content hash
        out = handler(self)
        if not self.exclusion_keywords:
            out.pop("exclusion_keywords", None)
        if not self.source_refs:
            out.pop("source_refs", None)
        if self.computed_from is None:
            out.pop("computed_from", None)
        if self.source_field_id is None:
            out.pop("source_field_id", None)
        if self.object_type is None:
            out.pop("object_type", None)
        for key in ("group", "whose", "part", "part_words", "value_kind", "measured_against", "does_not_count", "unit_as_printed", "distinguish"):
            if not getattr(self, key):
                out.pop(key, None)
        if not self.during_extraction:
            out.pop("during_extraction", None)
        return out

    def for_formulas(self) -> FormulaField:
        kinds = {FieldDataType.BOOLEAN: "yes_no", FieldDataType.DATE: "date", FieldDataType.STRING: "text", FieldDataType.ENUM: "text"}
        return FormulaField(
            id=self.field_id, name=self.name, kind="made" if self.computed_from or self.derived_rule else kinds.get(self.data_type, "number"),
            unit=self.unit, percent=self.data_type == FieldDataType.PERCENTAGE,
            choices=tuple(self.allowed_values or ()) if self.data_type == FieldDataType.ENUM else ())

    def rule_keys(self) -> list[str]:
        """The key of each rule this field holds, unique within the field: the checks a person can set, then the typed rules."""
        c = self.check_config
        to_target = c.sum_target is not None or bool(c.sum_target_field)
        checks = {
            "sum_of": c.sum_of and not to_target, "range": c.min_value is not None or c.max_value is not None, "non_negative": c.non_negative,
            "part_of": c.part_of, "ratio_of": len(c.ratio_of) == 2, "sum_target": c.sum_of and to_target,
        }
        return [*(f"le_of:{i}" for i in c.le_of), *(key for key, on in checks.items() if on), *(f"rule:{r.rule_id}" for r in self.rules)]

    def with_rules_replaced(self, **update) -> FieldDefinition:
        """This field with other checks or rules; a rule taken away takes its "during extraction" mark with it."""
        new = self.model_copy(update=update)
        kept = new.rule_keys()
        return new.model_copy(update={"during_extraction": [k for k in self.during_extraction if k in kept]})

    @model_validator(mode="after")
    def _during_names_rules(self) -> FieldDefinition:
        keys = self.rule_keys()
        for key in self.during_extraction:
            if key not in keys:
                raise ValueError(f"during_extraction names no rule: {key}")
        if any(isinstance(r, FormulaRule) and r.questions() and f"rule:{r.rule_id}" in self.during_extraction for r in self.rules):
            raise ValueError("A rule with a question to the report applies after extraction.")
        return self

    @model_validator(mode="after")
    def _derived_is_boolean(self) -> FieldDefinition:
        if self.derived_rule and self.data_type != FieldDataType.BOOLEAN:
            raise ValueError(f"{self.field_id}: derived_rule needs a boolean field")
        return self


class FieldQuality(BaseModel):
    field_id: str
    version: int
    first_audit_passed: bool = False
    audited_by: str | None = None
    audited_at: str | None = None


class SchemaRef(BaseModel):
    schema_id: str = Field(min_length=1)
    version: int = Field(ge=1)


class DataPointSchema(BaseModel):
    schema_id: str = Field(default_factory=lambda: new_id("sch"))
    name: str
    description: str = ""
    fields: list[FieldDefinition] = Field(default_factory=list)
    created_at: str = Field(default_factory=now_iso)
    version: int = 1
    release_flag: bool = False
    released_by: str | None = None
    released_at: str | None = None
    default_applicability: ApplicabilityRules | None = Field(
        default=None, description="Checked before every field's own applicability rules."
    )
    object_types: list[ObjectType] = Field(default_factory=list, description="What the fields with an `object_type` describe.")

    @model_serializer(mode="wrap")
    def _omit_unset_keys(self, handler):
        # an unset key stays out of the dump, so stored schemas keep their content hash
        out = handler(self)
        if self.default_applicability is None:
            out.pop("default_applicability", None)
        if not self.object_types:
            out.pop("object_types", None)
        return out

    @model_validator(mode="after")
    def _object_types_valid(self) -> DataPointSchema:
        type_ids = [t.type_id for t in self.object_types]
        type_of = {f.field_id: f.object_type for f in self.fields}
        for f in self.fields:
            if problem := distinguish_problem(f.distinguish):
                raise ValueError(f"{f.field_id}: {problem}")
            if f.object_type is None:
                continue
            if f.object_type not in type_ids:
                raise ValueError(f"{f.field_id}: names unknown object type {f.object_type}")
            if unfit := self._not_for_objects(f):
                raise ValueError(f"{f.field_id}: a field of an object type has no {unfit}")
            for r in f.rules:
                if problem := self._formula_not_for_objects(r, f.object_type, type_of):
                    raise ValueError(f"{f.field_id}: rule {r.rule_id}: {problem}")
        used = {f.object_type for f in self.fields}
        for type_id in type_ids:
            if type_ids.count(type_id) > 1:
                raise ValueError(f"object type {type_id} repeats")
            if type_id not in used:
                raise ValueError(f"object type {type_id} has no field")
        return self

    @staticmethod
    def _formula_not_for_objects(rule: FormulaRule, type_id: str, type_of: dict[str, str | None]) -> str | None:
        """Why a formula on a field of an object type is refused: it reads one object, and only fields of its type."""
        for read in rule.reads():
            if read.question:
                return "a question to the report does not work in an object type"
            if read.all_rows:
                return "total(…) does not work in an object type"
            if type_of.get(read.field_id) != type_id:
                return f"reads {read.field_id}, which is not a field of the object type {type_id}"
        return None

    @staticmethod
    def _not_for_objects(f: FieldDefinition) -> str | None:
        """The first thing the field sets that expects one value per company and period."""
        c = f.check_config
        other_rules = any(not isinstance(r, FormulaRule) for r in f.rules)
        return next((name for name, value in (
            ("rules except formulas", other_rules), ("xbrl_tags", f.xbrl_tags), ("derived_rule", f.derived_rule), ("computed_from", f.computed_from),
            ("planned_field_id", f.planned_field_id), ("part_of", c.part_of), ("sum_of", c.sum_of), ("le_of", c.le_of),
            ("ratio_of", c.ratio_of)) if value), None)

    @model_validator(mode="after")
    def _derived_inputs_valid(self) -> DataPointSchema:
        by_id = {f.field_id: f for f in self.fields}
        for f in self.fields:
            if not f.derived_rule:
                continue
            for i in dict.fromkeys((*f.derived_rule.all_of, *f.derived_rule.any_of)):
                src = by_id.get(i)
                if src is None or i == f.field_id:
                    raise ValueError(f"{f.field_id}: derived_rule names unknown or self field_id {i}")
                if src.data_type != FieldDataType.BOOLEAN:
                    raise ValueError(f"{f.field_id}: derived_rule input {i} is not a boolean field")
                if src.derived_rule:
                    raise ValueError(f"{f.field_id}: derived_rule input {i} is itself derived")
        return self

    @staticmethod
    def references(f: FieldDefinition) -> list[str]:
        c = f.check_config
        refs = [*c.sum_of, *c.le_of, *c.ratio_of, *([c.part_of] if c.part_of else []), *([c.sum_target_field] if c.sum_target_field else [])]
        for r in f.rules:
            refs += rule_inputs(r)
        if f.derived_rule:
            refs += [*f.derived_rule.all_of, *f.derived_rule.any_of]
        if f.computed_from:
            refs += f.computed_from.inputs
        return refs

    @staticmethod
    def _computed_problem(f: FieldDefinition, by_id: dict[str, FieldDefinition], computed: set[str], numeric: set) -> None:
        cf = f.computed_from
        if f.rules or f.derived_rule:
            raise ValueError(f"{f.field_id}: a computed field has no rules or derived_rule")
        want_boolean = cf.formula == "all_found"
        if (f.data_type == FieldDataType.BOOLEAN) != want_boolean or (not want_boolean and f.data_type not in numeric):
            raise ValueError(f"{f.field_id}: {cf.formula} gives a {'boolean' if want_boolean else 'numeric'} field")
        for i in cf.inputs:
            src = by_id.get(i)
            if src is None or i == f.field_id:
                raise ValueError(f"{f.field_id}: computed_from names unknown or self field_id {i}")
            if src.computed_from:
                raise ValueError(f"{f.field_id}: computed_from input {i} is itself computed")
            if not want_boolean and src.data_type not in numeric:
                raise ValueError(f"{f.field_id}: computed_from input {i} is not a number, currency amount or percentage")
            if src.derived_rule:
                raise ValueError(f"{f.field_id}: computed_from input {i} is a derived field")

    def formula_fields(self) -> list[FormulaField]:
        return [f.for_formulas() for f in self.fields]

    def release_problem(self) -> str | None:
        """Why a formula rule keeps this version from being released: its examples come first."""
        fields = self.formula_fields()
        return next((bad for f in self.fields for r in f.rules if isinstance(r, FormulaRule) and (bad := r.release_problem(fields))), None)

    @model_validator(mode="after")
    def _rules_valid(self) -> DataPointSchema:
        by_id = {f.field_id: f for f in self.fields}
        numeric = {FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE}
        formula_fields = self.formula_fields()
        seen: set[str] = set()
        for f in self.fields:
            for r in f.rules:
                bad = None
                if isinstance(r, FormulaRule) and not f.derived_rule:
                    r.check(formula_fields)
                else:
                    bad = self._rule_problem(r, f, by_id, numeric)
                if r.rule_id in seen:
                    bad = "rule_id repeats"
                seen.add(r.rule_id)
                if bad:
                    raise ValueError(f"rule {r.rule_id}: {bad}")
        return self

    @model_validator(mode="after")
    def _computed_valid(self) -> DataPointSchema:
        by_id = {f.field_id: f for f in self.fields}
        computed = {f.field_id for f in self.fields if f.computed_from}
        numeric = {FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE}
        for f in self.fields:
            if f.computed_from:
                self._computed_problem(f, by_id, computed, numeric)
            for i in self.references(f):
                if i in computed:
                    raise ValueError(f"{f.field_id}: names computed field {i}")
        return self

    @staticmethod
    def _rule_problem(r, f: FieldDefinition, by_id: dict[str, FieldDefinition], numeric: set) -> str | None:
        if f.derived_rule:
            return f"{f.field_id} is a derived field"
        names = rule_inputs(r)
        for i in names:
            src = by_id.get(i)
            if src is None:
                return f"unknown field {i}"
            if i == f.field_id:
                return f"names its own field {i}"
            if src.derived_rule:
                return f"names derived field {i}"
        if isinstance(r, (ThresholdRule, SeriesRule, ComputedRule)):
            for i in names + ([f.field_id] if isinstance(r, ComputedRule) else []):
                if by_id[i].data_type not in numeric:
                    return f"{i} is not a number, currency amount or percentage"
        if isinstance(r, ThresholdRule):
            for i in names:
                if by_id[i].data_type == FieldDataType.CURRENCY_AMOUNT and not by_id[i].unit:
                    return f"currency field {i} has no unit"
        if isinstance(r, LabelRule):
            src = by_id[r.field]
            if src.data_type != FieldDataType.ENUM:
                return f"{r.field} is not an enum field"
            if not set(r.not_in) <= set(src.allowed_values or []):
                return f"not_in holds values outside {r.field}'s allowed values"
        return None


class Alternative(BaseModel):
    """A value the extractor, a duplicate reading, the verifier, an adjudicator
    or a tagged fact offered but the row did not keep."""

    value: str | float | bool | None = None
    raw_value_text: str | None = None
    source: Literal["extractor", "duplicate", "verifier", "adjudicator", "tagged", "planned_move"]
    citations: list[Citation] = Field(default_factory=list)


class Correction(BaseModel):
    rule: Literal["label_map", "period_fill", "unit_scale", "planned_move"]
    attribute: Literal["value", "period_end", "unit", "field_id"]
    original: str | float | bool | None
    corrected: str | float | bool | None
    reason: str = Field(description="One sentence a reviewer can read, naming the evidence.")


class SecondReading(BaseModel):
    """A row broke a rule that applies during extraction, so its field was read once more."""

    used: bool = Field(description="True when the second reading is the row's value now.")
    value: str | float | bool | None = Field(default=None, description="The reading that was not kept; None when it found nothing.")
    unit: str | None = None
    page: int | None = None
    rules: list[str] = Field(description="The keys of the broken rules; `<field id>/<key>` for a rule another field holds.")


class SpecialCase(BaseModel):
    """One way in which a value is not simply a number in its own cell (`arp.extraction.special_cases.KINDS`)."""

    kind: str
    needs_person: bool = Field(description="False: a fixed rule settled it.")
    detail: str = Field(description="What was seen on the page.")


class ExtractedField(BaseModel):
    field_id: str
    field_name: str
    value: str | float | bool | None = Field(description="Normalized value per the field's data_type.")
    raw_value_text: str | None = Field(default=None, description="Verbatim text the value was parsed from.")
    citations: list[Citation] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    extractor_confidence: float | None = None
    verifier_confidence: float | None = None
    alternatives: list[Alternative] = Field(default_factory=list)
    grounded: bool = Field(default=False)
    verifier_notes: str | None = None
    conflicting_sources: bool = False
    review_reasons: list[ReasonCode] = Field(default_factory=list)
    provenance: ProvenanceInfo | None = Field(
        default=None, description="Which extractor/verifier model+prompt version produced this field."
    )
    value_state: ValueState = ValueState.NOT_FOUND
    not_found_reason: Literal["no_passage", "all_excluded", "some_excluded", "passages_silent", "held", "extraction_failed"] | None = None
    unit: str | None = Field(default=None, description="The unit as reported.")
    canonical_value: float | None = None
    canonical_unit: str | None = None
    scale_applied: float | None = None
    period_text: str | None = None
    period_start: str | None = Field(default=None, description="ISO date.")
    period_end: str | None = Field(default=None, description="ISO date.")
    basis: str | None = None
    qualifiers: list[str] = Field(default_factory=list)
    reported_precision: int | None = None
    fx_rate: float | None = None
    fx_rate_ref: str | None = None
    checks: list[CheckResult] = Field(default_factory=list)
    route_reasons: list[str] = Field(default_factory=list)
    route: RouteKind | None = Field(default=None, description="Set by the pipeline only; None on rows written before routing.")
    input_hash: str | None = None
    reused_from_run: str | None = None
    method: Literal["extracted", "tagged", "adjudicated"] = "extracted"
    corrections: list[Correction] = Field(default_factory=list, description="Deterministic auto-corrections applied to this row.")
    computed_used: list[dict] = Field(
        default_factory=list, description="A computed row: the input rows it was made of (field_id, period_end, value)."
    )
    object_type: str | None = Field(default=None, description="A fact about an object: the `type_id` of its object type.")
    object_name: str | None = Field(default=None, description="The object's name as printed.")
    second_reading: SecondReading | None = Field(default=None, description="Only on a row that broke a rule applying during extraction.")
    special_cases: list[SpecialCase] = Field(default_factory=list, description="Only on a value of an object that is one.")

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler):
        out = handler(self)
        if self.second_reading is None:
            out.pop("second_reading", None)
        if not self.special_cases:
            out.pop("special_cases", None)
        return out

    @model_validator(mode="before")
    @classmethod
    def _infer_value_state(cls, data):
        # Rows written before value_state existed: derive it from the value.
        if isinstance(data, dict) and "value_state" not in data:
            v = data.get("value")
            if v is None:
                state = ValueState.NOT_FOUND
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0:
                state = ValueState.ZERO
            else:
                state = ValueState.FOUND
            data = {**data, "value_state": state}
        return data


class ExtractionRecord(BaseModel):
    company_id: str
    ticker: str | None = None
    name: str
    schema_id: str
    run_id: str
    issuer_key: str = ""
    issuer_scheme: str = ""
    fields: list[ExtractedField] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    needs_review: bool = False
    held_documents: list[dict] = Field(default_factory=list)
    documents: list[dict] = Field(default_factory=list)
    generated_at: str = Field(default_factory=now_iso)


class PeriodValue(BaseModel):
    value: str | float | bool | None = None
    state: ValueState = ValueState.FOUND
    raw_value_text: str | None = None
    unit_text: str | None = None
    period_text: str | None = None
    planned_period_end: str | None = Field(
        default=None, description="The planned period (ISO date from the list given) this value belongs to, if any."
    )
    basis_text: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    # what only the shared call of the checked reading asks for a number (`shared_reading.py`); its checks use it, nothing stores it
    row_text: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    covers: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
