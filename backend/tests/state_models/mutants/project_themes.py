"""Planted bugs for tests/state_models/test_project_themes.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "T1-3", "file": "arp/domains/argus/projects/themes.py", "find": "if s.kind != \"theme\" or s.id not in others],\n", "replace": "],\n"},
    {"id": "T1-4", "file": "arp/domains/argus/projects/themes.py", "find": "t for t in stored.themes_taken if t not in others", "replace": "t for t in stored.themes_taken"},
]
# fmt: on
