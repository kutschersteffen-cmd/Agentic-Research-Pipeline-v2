"""Planted bugs for tests/state_models/test_analyses.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "AN1-1", "file": "arp/stewardship/voting_analysis.py", "find": "if doc is not None and doc[\"status\"] in ACTIVE:\n            raise AlreadyRunning", "replace": "if False:\n            raise AlreadyRunning"},
    {"id": "AN1-2", "file": "arp/stewardship/voting_analysis.py", "find": "ACTIVE = (\"queued\", \"running\")", "replace": "ACTIVE = (\"queued\",)"},
    {"id": "AN1-3", "file": "arp/stewardship/voting_analysis.py", "find": "\"answers\": last.get(\"answers\", [])", "replace": "\"answers\": []"},
    {"id": "AN1-4", "file": "arp/stewardship/voting_analysis.py", "find": "\"model\": last.get(\"model\")", "replace": "\"model\": None"},
    {"id": "AN1-5", "file": "arp/stewardship/voting_analysis.py", "find": "{\"status\": \"failed\", \"error\": error}", "replace": "{\"status\": \"failed\", \"error\": error, \"finished_at\": datetime.now(UTC).isoformat()}"},
]
# fmt: on
