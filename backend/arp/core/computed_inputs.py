"""A computed row is made from input rows (spec sector-schemas, slice 1). It is not made again when a reviewer edits or
rejects an input, so while an input's final value differs from the value used, the row is neither approved nor published."""

from __future__ import annotations

from collections.abc import Callable

from arp.core.review_state import same_value

INPUT_CHANGED = "An input was changed. Run again."


def changed_inputs(item_key: Callable[[str, str | None], str], used: list[dict], decisions: dict[str, dict]) -> list[str]:
    """Field ids of the inputs whose final decision rejected the value the row was made from, or edited its value, unit or period.
    `decisions` are the run's effective (final) decisions by item key; `item_key(field_id, period_end)` names an input's item."""
    out = []
    for u in used:
        d = decisions.get(item_key(u["field_id"], u.get("period_end")))
        if d is None:
            continue
        kind = d.get("decision")
        if kind == "reject":
            out.append(u["field_id"])
        elif kind in ("correct", "edit"):
            edit = d.get("edited_value") or d.get("corrected_value") or {}
            if (
                ("value" in edit and not same_value(edit["value"], u.get("value")))
                or ("unit" in edit and edit["unit"] != u.get("unit"))
                or ("period_end" in edit and edit["period_end"] != u.get("period_end"))
            ):
                out.append(u["field_id"])
    return out
