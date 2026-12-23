"""Planted bugs for tests/state_models/test_argus_projects.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "PJ1-1", "file": "arp/domains/argus/projects/store.py", "find": "        if changed:\n            row.rev += 1", "replace": "        if True:\n            row.rev += 1"},
    {"id": "PJ1-2", "file": "arp/domains/argus/projects/store.py", "find": "            changed |= settings != _project(row).settings.model_dump(mode=\"json\")\n", "replace": ""},
    {"id": "PJ1-3", "file": "arp/domains/argus/projects/store.py", "find": "            changed |= rules != row.review\n", "replace": ""},
]
# fmt: on
