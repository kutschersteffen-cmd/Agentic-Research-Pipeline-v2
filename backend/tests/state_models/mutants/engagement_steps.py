"""Planted bugs for tests/state_models/test_engagement_steps.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "E1-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "return max(current, reached, key=MILESTONE_ORDER.index)", "replace": "return reached"},
    {"id": "E2-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "MilestoneStage.RESPONSE_RECEIVED if answered else MilestoneStage.CONTACTED", "replace": "MilestoneStage.RESPONSE_RECEIVED"},
    {"id": "E3-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "if not store.is_open(company_id, engagement_id):", "replace": "if False:"},
    {"id": "E4-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "    with store.lock(company_id):\n        before =", "replace": "    store.set_next_step(company_id, engagement_id, body.title, None) if body.next_step else None\n    with store.lock(company_id):\n        before ="},
]
# fmt: on
