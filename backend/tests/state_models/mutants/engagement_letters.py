"""Planted bugs for tests/state_models/test_engagement_letters.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "D1-3", "file": "arp/stewardship/drafting.py", "find": 'if text is not None or "subject" in given:', "replace": "if text is not None:"},
    {"id": "D1-2", "file": "arp/stewardship/drafting.py", "find": 'if needs_legal and not draft.get("legal_check"):', "replace": "if False:"},
    {"id": "D2-2", "file": "arp/stewardship/drafting.py", "find": 'raise ValueError("A sent draft cannot change")', "replace": "pass"},
]
# fmt: on
