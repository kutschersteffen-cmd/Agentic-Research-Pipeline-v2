"""Planted bugs for tests/state_models/test_computed_fields.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "C1-1", "file": "arp/publish/candidates.py", "find": "if f.get(\"computed_used\") and changed_inputs(input_item_key(row[\"issuer_key\"]), f[\"computed_used\"], decisions):", "replace": "if False:"},
    {"id": "C1-2", "file": "arp/core/computed_inputs.py", "find": "if kind == \"reject\":", "replace": "if False:"},
    {"id": "C1-3", "file": "arp/core/computed_inputs.py", "find": "not same_value(edit[\"value\"], u.get(\"value\"))", "replace": "False"},
    {"id": "C1x-1", "file": "arp/core/computed_inputs.py", "find": "not same_value(edit[\"value\"], u.get(\"value\"))", "replace": "True"},
]
# fmt: on
