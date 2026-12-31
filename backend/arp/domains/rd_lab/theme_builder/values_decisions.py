"""What a person decided about the values of a list, and the approvals of its clear values (spec theme-lab-values, slice 2).

A decision and an approval count for the row the person saw: they keep its `read_at`, so a value read again from a new report is open again.
They stand in one document of the theme version in `theme_lab_values`, beside the limits and the submitted copy.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.governance import GovernanceError
from arp.schemas.datapoints import FieldDataType, FieldDefinition

NAMESPACE = "theme_lab_values"
MAX_TEXT = 2000
Answer = Literal["approved", "corrected", "rejected"]


class StoredDecision(BaseModel):
    state: Answer
    value: str | float | bool | None = None
    by: str
    at: str
    note: str | None = None
    read_at: str  # the row the person saw


class ValueApproval(BaseModel):
    read_at: str
    by: str
    at: str


class ValueDoc(BaseModel):
    decisions: dict[str, StoredDecision] = Field(default_factory=dict)  # by `pair`
    approvals: dict[str, ValueApproval] = Field(default_factory=dict)  # of clear values, by `pair`


def pair(company_id: str, field_id: str) -> str:
    return f"{company_id}|{field_id}"


def decision_for(doc: ValueDoc, company_id: str, field_id: str, read_at: str) -> StoredDecision | None:
    found = doc.decisions.get(pair(company_id, field_id))
    return found if found is not None and found.read_at == read_at else None


def approval_for(doc: ValueDoc, company_id: str, field_id: str, read_at: str) -> ValueApproval | None:
    found = doc.approvals.get(pair(company_id, field_id))
    return found if found is not None and found.read_at == read_at else None


class ValueStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    @staticmethod
    def key(builder_key: str) -> str:
        return f"decisions:{builder_key}"

    def get(self, builder_key: str) -> ValueDoc:
        return ValueDoc.model_validate(self._repo.get(self.key(builder_key)) or {})

    def change(self, builder_key: str, edit: Callable[[ValueDoc], None], guard: Callable[[], None] = lambda: None) -> ValueDoc:
        """Edits the document while nobody else can; `guard` runs under the lock and may refuse."""
        def work(stored: dict | None) -> dict:
            guard()
            doc = ValueDoc.model_validate(stored or {})
            edit(doc)
            return doc.model_dump(mode="json")

        return ValueDoc.model_validate(self._repo.update(self.key(builder_key), work))


def _number(raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float | str):
        raise GovernanceError("This value has to be a number.", 422)
    try:
        number = float(raw)
    except ValueError as exc:
        raise GovernanceError("This value has to be a number.", 422) from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise GovernanceError("This value has to be a number.", 422)
    return number


def _yes_no(raw: object) -> bool:
    answers = {"yes": True, "true": True, "no": False, "false": False}
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str) and raw.strip().casefold() in answers:
        return answers[raw.strip().casefold()]
    raise GovernanceError("This value has to be yes or no.", 422)


def typed(definition: FieldDefinition, raw: object) -> str | float | bool:
    """The value a person typed, in the type of the field; 422 with a sentence when it does not fit."""
    kind = definition.data_type
    if kind in (FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE):
        number = _number(raw)
        low, high = definition.check_config.min_value, definition.check_config.max_value
        if low is not None and number < low:
            raise GovernanceError(f"This value has to be at least {low:g}.", 422)
        if high is not None and number > high:
            raise GovernanceError(f"This value has to be at most {high:g}.", 422)
        return number
    if kind == FieldDataType.BOOLEAN:
        return _yes_no(raw)
    if kind == FieldDataType.ENUM:
        if not isinstance(raw, str) or raw not in (definition.allowed_values or []):
            raise GovernanceError(f"This value has to be one of: {', '.join(definition.allowed_values or [])}.", 422)
        return raw
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_TEXT:
        raise GovernanceError(f"This value has to be text of up to {MAX_TEXT:,} characters.", 422)
    return raw.strip()
