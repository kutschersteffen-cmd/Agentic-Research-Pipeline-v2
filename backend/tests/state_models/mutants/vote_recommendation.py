"""Planted bugs for tests/state_models/test_vote_recommendation.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "V1-1", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "    if rec[\"status\"] == \"approved\":\n        raise VoteRefused(409, FINAL)\n    if direction not in DIRECTIONS:", "replace": "    if direction not in DIRECTIONS:"},
    {"id": "V1-2", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "if existing and existing[\"status\"] == \"approved\":", "replace": "if False:"},
    {"id": "V2-1", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "authors = [rec[\"evaluated_by\"] or \"\", rec[\"override_by\"] or \"\"]", "replace": "authors = [rec[\"override_by\"] or \"\"]"},
    {"id": "V2-2", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "authors = [rec[\"evaluated_by\"] or \"\", rec[\"override_by\"] or \"\"]", "replace": "authors = [rec[\"evaluated_by\"] or \"\"]"},
    {"id": "V3-1", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "\"prev_hash\": prev[\"hash\"] if prev else GENESIS", "replace": "\"prev_hash\": GENESIS"},
    {"id": "V3-2", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "return {**event, \"hash\": event_digest(event)}", "replace": "return {**event, \"hash\": event_digest({**event, \"actor\": \"x\"})}"},
    {"id": "V4-1", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "if existing and existing[\"status\"] == \"override_requested\":", "replace": "if False:"},
    {"id": "V5-1", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "    if rec[\"status\"] == \"refer\":\n        raise VoteRefused(409, \"A refer recommendation needs an override first\")\n", "replace": ""},
    {"id": "V6-1", "file": "arp/domains/stewardiq/vote_workflow.py", "find": "if existing and all(existing[k] == v for k, v in fresh.items()):", "replace": "if False:"},
    {"id": 'V7-1', "file": 'arp/domains/stewardiq/vote_workflow.py', "find": 'for k in ("status", "final_direction", "override_by", "override_reason")', "replace": 'for k in ("status", "override_by", "override_reason")'},
    {"id": 'V7-2', "file": 'arp/domains/stewardiq/vote_workflow.py', "find": 'or rec["override_by"] != actor:', "replace": ':'},
]
# fmt: on
