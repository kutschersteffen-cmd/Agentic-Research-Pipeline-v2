"""Planted bugs for tests/state_models/test_theme_node_codes.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "C1-1", "file": "arp/domains/rd_lab/theme_graph_review.py", "find": "if status == \"rejected\" or status == _RESULT_STATUS[decision]:", "replace": "if status == _RESULT_STATUS[decision]:"},
    {"id": "C2-1", "file": "arp/domains/rd_lab/theme_graph_codes.py", "find": "            elif key in linked:", "replace": "            elif False:"},
    {"id": "C3-1", "file": "arp/domains/rd_lab/theme_graph_codes.py", "find": "if own and not approves_own:", "replace": "if False:"},
]
# fmt: on
