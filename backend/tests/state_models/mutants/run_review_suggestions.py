"""Planted bugs for tests/state_models/test_run_review_suggestions.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "RS1-1", "file": "arp/run_review/store.py", "find": "if hit.state != \"open\":", "replace": "if False:"},
    {"id": "RS2-1", "file": "arp/run_review/agent.py", "find": "MAX_SUGGESTIONS = 5", "replace": "MAX_SUGGESTIONS = 6"},
    {"id": "RS3-1", "file": "arp/run_review/store.py", "find": "if current is not None and StoredReview.model_validate(current).status == \"running\":", "replace": "if current is not None and StoredReview.model_validate(current).status == \"never\":"},
    {"id": "RS4-1", "file": "arp/run_review/store.py", "find": "\"status\": \"failed\", \"error\": INTERRUPTED, \"finished_at\": now_iso()", "replace": "\"status\": \"running\", \"error\": INTERRUPTED, \"finished_at\": now_iso()"},
]
# fmt: on
