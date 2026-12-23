"""Planted bugs for tests/state_models/test_engagement_campaigns.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "C0-1", "file": "arp/domains/stewardiq/desk/campaign_actions.py", "find": "letter.fixed = letters.facts(company)", "replace": "_ = letters.facts(company)"},
    {"id": "C1-4", "file": "arp/domains/stewardiq/desk/campaign_actions.py", "find": 'need_state(campaign, "draft", "in_review", "approved")', "replace": "pass"},
    {"id": "C2-4", "file": "arp/domains/stewardiq/desk/campaign_sending.py", "find": 'need_state(campaign, "approved")', "replace": "pass"},
    {"id": "C3-2", "file": "arp/domains/stewardiq/desk/campaign_actions.py", "find": "campaign.authors.append(self.actor.user_id)", "replace": "pass"},
    {"id": "C4-1", "file": "arp/domains/stewardiq/desk/campaigns.py", "find": "check if check and check.of == self.words_for_legal(company) else None", "replace": "check"},
]
# fmt: on
