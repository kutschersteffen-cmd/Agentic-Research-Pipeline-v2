"""Planted bugs for tests/state_models/test_schema_draft.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "SD1-1", "file": "arp/extraction/schema_drafts.py", "find": "\"done\": {\"saved\"}}", "replace": "\"done\": {\"saved\", \"running\"}}"},
    {"id": "SD3-1", "file": "arp/extraction/schema_drafts.py", "find": "\"done\": {\"saved\"}}", "replace": "\"done\": {\"saved\"}, \"failed\": {\"done\"}}"},
    {"id": "SD2-1", "file": "arp/extraction/schema_drafts.py", "find": "\"done\": {\"saved\"}}", "replace": "\"done\": {\"saved\"}, \"failed\": {\"saved\"}}"},
]
# fmt: on
