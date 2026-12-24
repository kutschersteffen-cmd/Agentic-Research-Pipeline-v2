"""Planted bugs for tests/state_models/test_vote_reviews.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "VR1-1", "file": "arp/domains/stewardiq/vote_reviews.py", "find": "    confirmed = given[\"cause\"] is None and given[\"direction\"] == rec.policy_direction\n", "replace": "    confirmed = given[\"cause\"] is None and given[\"direction\"] == rec.policy_direction\n    rec.policy_direction = given[\"direction\"]\n"},
    {"id": "VR2-1", "file": "arp/domains/stewardiq/vote_reviews.py", "find": "if current[\"status\"] != expected:", "replace": "if False:"},
    {"id": "VR2-2", "file": "arp/domains/stewardiq/vote_reviews.py", "find": "        _set_status(dsn, item_id, status, \"new\")\n", "replace": ""},
    {"id": "VR3-1", "file": "arp/domains/stewardiq/vote_reviews.py", "find": "\"current\": rating, \"history\": _all(doc),", "replace": "\"current\": rating, \"history\": [],"},
]
# fmt: on
