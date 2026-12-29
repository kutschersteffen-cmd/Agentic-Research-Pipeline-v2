"""Planted bugs for tests/state_models/test_theme_ratings.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "TW8-1", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "    if unclear_levels:\n", "replace": "    if False:\n"},
]
# fmt: on
