"""Planted bugs for tests/state_models/test_gap_searches.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "GF1-1", "file": "arp/stewardship/voting_gaps.py", "find": "if doc is not None and doc[\"status\"] in ACTIVE:\n            raise AlreadyRunning", "replace": "if False:\n            raise AlreadyRunning"},
    {"id": "GF1-2", "file": "arp/stewardship/voting_gaps.py", "find": "ACTIVE = (\"queued\", \"running\")", "replace": "ACTIVE = (\"queued\",)"},
    {"id": "GF1-3", "file": "arp/stewardship/voting_gaps.py", "find": "\"results\": old.get(\"results\", {}), \"documents\": []", "replace": "\"results\": {}, \"documents\": []"},
]
# fmt: on
