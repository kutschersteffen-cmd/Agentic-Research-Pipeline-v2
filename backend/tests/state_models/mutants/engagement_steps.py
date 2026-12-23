"""Planted bugs for tests/state_models/test_engagement_steps.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "E1-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "return max(current, reached, key=MILESTONE_ORDER.index)", "replace": "return reached"},
    {"id": "E2-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "MilestoneStage.RESPONSE_RECEIVED if answered else MilestoneStage.CONTACTED", "replace": "MilestoneStage.RESPONSE_RECEIVED"},
    {"id": "E3-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "if not store.is_open(company_id, engagement_id):", "replace": "if False:"},
    {"id": "E4-1", "file": "arp/domains/stewardiq/contact_log.py", "find": "    with store.lock(company_id):\n        before =", "replace": "    store.set_next_step(company_id, engagement_id, body.title, None) if body.next_step else None\n    with store.lock(company_id):\n        before ="},
    {"id": 'E5-1', "file": 'arp/domains/stewardiq/desk/engagement_actions.py', "find": 'if STAGES.index(body.step) <= STAGES.index(top_stage(', "replace": 'if False and STAGES.index(body.step) <= STAGES.index(top_stage('},
    {"id": 'E6-1', "file": 'arp/domains/stewardiq/desk/engagement_actions.py', "find": 'if (engagement.row.status in OPEN_ENGAGEMENT) == closed:', "replace": 'if False:'},
    {"id": 'E7-1', "file": 'arp/domains/stewardiq/desk/engagement_actions.py', "find": '"state": "waiting", "check": None}', "replace": '"state": (e.details.get("joint") or {}).get("state", "waiting"), "check": None}'},
    {"id": 'E8-1', "file": 'arp/domains/stewardiq/desk/engagement_results.py', "find": 'if promise["status"] not in OPEN_COMMITMENT:', "replace": 'if False:'},
    {"id": "E9-1", "file": "arp/domains/stewardiq/desk/engagement_results.py", "find": ' and p["commitment_id"] not in partly', "replace": ""},
]
# fmt: on
