"""Planted bugs for tests/state_models/test_rule_formulas.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "F1-8", "file": "arp/db/fields.py", "find": "if problem := schema.release_problem():", "replace": "if False:"},
    {"id": "F1-9", "file": "arp/schemas/rules.py", "find": "if got != example.expect:", "replace": "if got == 'not_checked':"},
]
# fmt: on
