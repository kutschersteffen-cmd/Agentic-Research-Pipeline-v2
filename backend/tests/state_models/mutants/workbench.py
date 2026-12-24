"""Planted bugs for tests/state_models/test_workbench.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "W1-1", "file": "arp/domains/argus/projects/workbench.py", "find": "    if _status(doc, run_store) != \"done\":", "replace": "    if False:"},
    {"id": "W1-2", "file": "arp/domains/argus/projects/workbench.py", "find": "if not equals_candidate(p) and p.rev != doc[\"project_rev\"]:", "replace": "if False:"},
    {"id": "W1-3", "file": "arp/domains/argus/projects/workbench.py", "find": "if not equals_candidate(p) and p.rev != doc[\"project_rev\"]:", "replace": "if p.rev != doc[\"project_rev\"]:"},
]
# fmt: on
