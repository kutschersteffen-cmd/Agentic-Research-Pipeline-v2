"""Which schema field a provider metric most likely means (spec provider-benchmark, decision 5)."""

from __future__ import annotations

import re

from pydantic import BaseModel

_STOP = {"the", "of", "a", "an", "and", "in", "to", "for", "total", "value"}
MIN_SCORE = 0.3


class MappingRow(BaseModel):
    provider_code: str
    provider_name: str
    data_type: str
    field_id: str | None = None
    field_name: str | None = None
    tolerance_pct: float = 1.0
    scale: float = 1.0
    confirmed: bool = False


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _STOP


def suggest_field(code: str, name: str, fields: list[tuple[str, str]]) -> tuple[str, str] | None:
    """The (field id, field name) whose name shares most tokens with `<code> <name>` (Jaccard, at least 0.3);
    a tie goes to the field that comes first."""
    wanted = _tokens(f"{code} {name}")
    best, best_score = None, 0.0
    for field_id, field_name in fields:
        theirs = _tokens(field_name)
        score = len(wanted & theirs) / len(wanted | theirs) if wanted | theirs else 0.0
        if score > best_score:
            best, best_score = (field_id, field_name), score
    return best if best_score >= MIN_SCORE else None


def new_row(code: str, name: str, data_type: str, fields: list[tuple[str, str]]) -> MappingRow:
    hit = suggest_field(code, name, fields)
    return MappingRow(
        provider_code=code, provider_name=name, data_type=data_type, field_id=hit[0] if hit else None,
        field_name=hit[1] if hit else None, tolerance_pct=1.0 if data_type == "number" else 0.0,
    )


def merge_rows(old: list[MappingRow], metrics: list[tuple[str, str, str]], fields: list[tuple[str, str]]) -> list[MappingRow]:
    """After a new upload: a metric still in the file keeps its row (name and type refreshed), a new one gets a
    suggestion, one that left the file goes. `metrics` is (code, name, data type)."""
    kept = {r.provider_code: r for r in old}
    return [
        kept[code].model_copy(update={"provider_name": name, "data_type": data_type}) if code in kept
        else new_row(code, name, data_type, fields)
        for code, name, data_type in metrics
    ]
