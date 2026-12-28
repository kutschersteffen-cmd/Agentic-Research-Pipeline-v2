"""The stored values that went into key figures, for the audit trail of an answer (spec agent-audit-trail)."""
from __future__ import annotations

from collections.abc import Iterable

from arp.core.fiscal_year import fiscal_year_of
from arp.platform.semantic import working
from arp.platform.semantic.key_figure_values import KeyFigureValues, amount
from arp.platform.semantic.key_figures import BY_ID, formula_lines
from arp.platform.semantic.ports import StoredFact

COLUMNS = ["company", "key_figure", "input", "input_year", "input_value", "unit", "period_end", "source", "trust"]


def note_inputs(worked_out: KeyFigureValues, facts: Iterable[StoredFact], names: dict[str, str]) -> None:
    """One row for each input of each key figure among `facts`, with the formulas in the text of the step."""
    if not working.recording():
        return
    rows, used = [], []
    for company, figure, period in dict.fromkeys((f.company_uuid, f.field_id, f.period_end) for f in facts if f.field_id in BY_ID):
        used.append(figure)
        rows += [[names.get(company, company), BY_ID[figure].name, name, fiscal_year_of(f.period_end), amount(f), f.canonical_unit or f.unit, f.period_end, f.source, str(f.tier)]
                 for name, f in worked_out.inputs[(company, figure, period)]]
    if rows:
        formulas = dict.fromkeys(line for figure in dict.fromkeys(used) for line in formula_lines(BY_ID[figure]))
        working.note(working.Working("key_figures", COLUMNS, rows, facts={"formulas": "; ".join(formulas)}))
