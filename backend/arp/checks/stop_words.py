"""Words the calibration agent learned from values that were wrong: a value printed beside one of them waits for a person."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from arp.checks.types import threshold_ref
from arp.schemas.datapoints import CheckOutcome, CheckResult, ExtractedField, FieldDefinition, Severity

CHECK_ID = "learned.stop_word"


def words_of(row: dict[str, Any]) -> list[str]:
    """The words a stored row stands beside in the report: its quotes and the name of its object."""
    text = " ".join([*(c.get("quote") or "" for c in row.get("citations") or []), row.get("object_name") or "", row.get("period_text") or ""])
    return list(dict.fromkeys(w.casefold() for w in re.findall(r"[^\W\d_]+", text)))


def says(row: dict[str, Any], stop_words: Iterable[str]) -> str | None:
    """The first of the words the row stands beside."""
    beside = set(words_of(row))
    return next((w for w in stop_words if w.casefold() in beside), None)


def check_stop_words(spec: FieldDefinition, field: ExtractedField, ctx) -> list[CheckResult]:
    if not spec.check_config.stop_words:
        return []  # nothing learned: no result at all, so rows of other fields keep their check list
    row = {"citations": [{"quote": c.quote} for c in field.citations], "object_name": field.object_name, "period_text": field.period_text}
    word = says(row, spec.check_config.stop_words) if field.value is not None else None
    return [CheckResult(
        check_id=CHECK_ID, layer=3, outcome=CheckOutcome.FAIL if word else CheckOutcome.PASS, severity=Severity.BLOCK,
        detail=f'"{word}" stands beside the value; earlier values beside it were wrong' if word else "", threshold_ref=threshold_ref(spec, "stop_words"))]
