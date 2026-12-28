"""The stored values that went into key figures, for the audit trail of an answer (spec agent-audit-trail)."""
from __future__ import annotations

import ast
from collections.abc import Iterable

from arp.core.fiscal_year import fiscal_year_of
from arp.platform.semantic import working
from arp.platform.semantic.key_figure_values import KeyFigureValues, amount
from arp.platform.semantic.key_figures import AVERAGE, BY_ID, STORED, KeyFigure, formula_lines, name_of, tree
from arp.platform.semantic.ports import StoredFact

COLUMNS = ["company", "key_figure", "input", "input_year", "input_value", "unit", "period_end", "source", "trust"]
MAX_CHECKED = 50  # key figures that are calculated again; a ranking lists thousands
_SIGNS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}


def note_inputs(worked_out: KeyFigureValues, facts: Iterable[StoredFact], names: dict[str, str]) -> None:
    """One row for each input of each key figure among `facts`, with the formulas in the text of the step."""
    if not working.recording():
        return
    rows, used, figures = [], [], []
    for company, figure, period in dict.fromkeys((f.company_uuid, f.field_id, f.period_end) for f in facts if f.field_id in BY_ID):
        used.append(figure)
        inputs = worked_out.inputs[(company, figure, period)]
        if len(figures) < MAX_CHECKED:
            places = {(name, fiscal_year_of(f.period_end)): len(rows) + i for i, (name, f) in enumerate(inputs)}
            shown = amount(next(f for f in worked_out.facts if (f.company_uuid, f.field_id, f.period_end) == (company, figure, period)))
            label = f"{names.get(company, company)}: {BY_ID[figure].name}, {fiscal_year_of(period)}"
            figures.append(working.Figure(label, shown, "input_value", expression=_expression(BY_ID[figure], fiscal_year_of(period), places)))
        rows += [[names.get(company, company), BY_ID[figure].name, name, fiscal_year_of(f.period_end), amount(f), f.canonical_unit or f.unit, f.period_end, f.source, str(f.tier)]
                 for name, f in inputs]
    if rows:
        formulas = dict.fromkeys(line for figure in dict.fromkeys(used) for line in formula_lines(BY_ID[figure]))
        working.note(working.Working("key_figures", COLUMNS, rows, figures, facts={"formulas": "; ".join(formulas)}))


def _expression(figure: KeyFigure, year: int, places: dict[tuple[str, int], int]) -> str:
    """The formula with the place of each input: "{0} / (({1} + {2}) / 2) * 100"."""
    def said(node: ast.expr, year: int) -> str:
        match node:
            case ast.Name(id=key):
                return f"{{{places[(name_of(key), year)]}}}" if key in STORED else said(tree(BY_ID[key].formula), year)
            case ast.Constant(value=number):
                return str(number)
            case ast.Call(func=ast.Name(id=name), args=[balance]) if name == AVERAGE:
                return f"(({said(balance, year)} + {said(balance, year - 1)}) / 2)"
            case ast.BinOp(left=left, op=op, right=right):
                return f"({said(left, year)} {_SIGNS[type(op)]} {said(right, year)})"
        raise ValueError(f"not a part of a key figure's formula: {ast.unparse(node)}")

    return said(tree(figure.formula), year)[1:-1] if figure.unit != "%" else f"{said(tree(figure.formula), year)} * 100"
