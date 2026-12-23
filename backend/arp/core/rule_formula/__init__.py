"""Rule formulas (spec rule-formulas): one line of text such as `about([Total], [Part 1] + [Part 2], 2 %)`, kept as a tree of plain
dicts, written back as text and as a sentence, and checked against values.

Nothing here knows schemas or runs: the fields come in as `FormulaField`, the values through a `Facts` function. A formula is never
run as code. `tree` is what all others share, `reading` goes from text to tree, `writing` back, `stored` looks at trees that did
not come from a text, `checking` answers what a rule says about values. The browser writes the same sentence in
`frontend/src/lib/formulaSentence.ts`; both are tested on `backend/tests/fixtures/rule_formulas.json`."""

from arp.core.rule_formula.checking import Fact, Facts, Outcome, Reason, Verdict, example_facts, in_sectors, run_rule, values_read
from arp.core.rule_formula.reading import MAX_CHARACTERS, parse
from arp.core.rule_formula.stored import check_shape, check_tree
from arp.core.rule_formula.tree import FormulaError, FormulaField, Read, Tree, reads, rename_fields, rename_key
from arp.core.rule_formula.units import read_unit
from arp.core.rule_formula.writing import rule_sentence, say, write

__all__ = [
    "MAX_CHARACTERS", "Fact", "Facts", "FormulaError", "FormulaField", "Outcome", "Read", "Reason", "Tree", "Verdict", "check_shape", "check_tree",
    "example_facts", "in_sectors", "parse", "read_unit", "reads", "rename_fields", "rename_key", "rule_sentence", "run_rule", "say", "values_read", "write",
]
