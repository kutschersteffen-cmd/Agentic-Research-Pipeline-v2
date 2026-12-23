"""Planted bugs for tests/state_models/test_engagement_list.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "L1-1", "file": "arp/domains/stewardiq/desk/lists.py", "find": "    if not entry.individual_theme:", "replace": "    if False:"},
    {"id": "L2-1", "file": "arp/domains/stewardiq/desk/lists.py", "find": "    elif also:", "replace": "    elif False:"},
    {"id": "L2-2", "file": "arp/domains/stewardiq/desk/lists.py", "find": "    if entry.not_engaged_reason == change.reason:", "replace": "    if False:"},
    {"id": "L3-1", "file": "arp/domains/stewardiq/desk/lists.py", "find": "            if lst.version != version:", "replace": "            if False:"},
]
# fmt: on
