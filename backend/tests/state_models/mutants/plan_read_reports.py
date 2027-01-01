"""Planted bugs for tests/state_models/test_plan_read_reports.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "P8-1", "file": "arp/orchestration/plan_steps.py", "find": "if launch_key is not None and (found := _launched_before(run_store, launch_key)):", "replace": "if False:"},
    {"id": "P8-2", "file": "arp/orchestration/plan_steps.py", "find": "for n in range(int(attempt), 0, -1):", "replace": "for n in [int(attempt)]:"},
    {"id": "P8-3", "file": "arp/orchestration/plan_steps.py", "find": "_BROKEN_OFF = {\"failed\", \"cancelled\"}", "replace": "_BROKEN_OFF = {\"failed\", \"cancelled\", \"completed\"}"},
]
# fmt: on
