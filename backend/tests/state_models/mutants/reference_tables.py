"""Planted bugs for tests/state_models/test_reference_tables.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "T1-1", "file": "arp/domains/transition/reference_tables.py", "find": "version=t.newest.version + 1 if t.newest else 1, body", "replace": "version=rev, body"},
    {"id": "T1-2", "file": "arp/domains/transition/reference_tables.py", "find": "older=[*t.older, *([t.newest] if t.newest else [])])\n\n", "replace": "older=t.older)\n\n"},
    {"id": "T1-3", "file": "arp/domains/transition/reference_tables.py", "find": "if body is None and _get(table_id).newest is None:", "replace": "if body is None:"},
]
# fmt: on
