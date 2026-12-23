"""Shared check context and threshold-key primitives (breaks `checks` internal import cycle)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from dataclasses import field as dc_field
from functools import cached_property
from typing import Any

from arp.core.rule_formula import FormulaField
from arp.schemas.common import CompanyRef, SourceDocument
from arp.schemas.datapoints import CheckResult, DataPointSchema, ExtractedField, FieldDefinition, RuleQuestionAnswer

Answers = dict[tuple[str | None, str], RuleQuestionAnswer]  # by the period end of the checked row and the question


@dataclass
class CheckContext:
    company: CompanyRef
    issuer_key: str
    schema: DataPointSchema
    documents_by_id: dict[str, SourceDocument]
    record_fields: list[ExtractedField]
    history: Any = None
    references: dict[str, list[Any]] = dc_field(default_factory=dict)  # item key -> other-source values
    answers: Answers = dc_field(default_factory=dict)  # to the questions formula rules ask the report

    @cached_property
    def formula_fields(self) -> list[FormulaField]:
        return self.schema.formula_fields()


Check = Callable[[FieldDefinition, ExtractedField, CheckContext], list[CheckResult]]
ModelCheck = Callable[[FieldDefinition, ExtractedField, CheckContext], Awaitable[list[CheckResult]]]


def threshold_ref(spec: FieldDefinition, name: str) -> str:
    return f"{spec.field_id}:v{spec.version}:check_config.{name}"
