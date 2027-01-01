"""Rule formulas (spec rule-formulas): one line of text such as `about([Total], [Part 1] + [Part 2], 2 %)`, kept as a tree of plain
dicts, written back as text and as a sentence, and checked against values.

Nothing here knows schemas or runs: the fields come in as `FormulaField`, the values through a `Facts` function. A formula is never
run as code. `tree` is what all others share, `reading` goes from text to tree, `writing` back, `stored` looks at trees that did
not come from a text, `checking` answers what a rule says about values. `calculation_text` and `calculating` do the same for calculations
(spec calculation-workbench), whose last line gives a number instead of yes or no. The browser writes the same sentence in
`frontend/src/lib/formulaSentence.ts`; both are tested on `backend/tests/fixtures/rule_formulas.json`."""

from arp.core.rule_formula.calculating import Calculated, NotKnownYet, Parts, Refused, calculate, plain_number
from arp.core.rule_formula.calculation_text import parse_calculation, result_unit_differs, write_calculation
from arp.core.rule_formula.checking import Fact, Facts, Outcome, Reason, Verdict, example_facts, run_rule, values_read
from arp.core.rule_formula.reading import MAX_CHARACTERS, parse
from arp.core.rule_formula.stored import check_stored, check_tree
from arp.core.rule_formula.tree import (
    NO_TABLES,
    FormulaError,
    FormulaField,
    FormulaTable,
    Read,
    TableRow,
    Tree,
    reads,
    rename_fields,
    rename_key,
)
from arp.core.rule_formula.units import Unit, fit, read_unit, times
from arp.core.rule_formula.writing import rule_sentence, write

__all__ = [
    "MAX_CHARACTERS", "NO_TABLES", "Calculated", "Fact", "Facts", "FormulaError", "FormulaField", "FormulaTable", "NotKnownYet", "Outcome", "Parts", "Read", "Reason", "Refused", "TableRow", "Tree", "Unit",
    "Verdict", "calculate", "check_stored", "check_tree", "example_facts", "fit", "parse", "parse_calculation", "plain_number",
    "read_unit", "reads", "rename_fields", "rename_key", "result_unit_differs", "rule_sentence", "run_rule", "times", "values_read", "write",
    "write_calculation",
]
