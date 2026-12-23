"""Planted bugs for tests/state_models/test_vote_shadow.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "F1-1", "file": "arp/domains/stewardiq/vote_season.py", "find": "    if is_frozen(latest):\n        raise VoteRefused(409, \"Meeting is frozen\")", "replace": "    if False:\n        raise VoteRefused(409, \"Meeting is frozen\")"},
    {"id": "F1-2", "file": "arp/domains/stewardiq/vote_season.py", "find": "\"sha256\": snapshot_sha256(snapshot),", "replace": "\"sha256\": snapshot_sha256(snapshot[:-1]),"},
    {"id": "F1-3", "file": "arp/domains/stewardiq/vote_season.py", "find": "return {**latest, \"reopened_at\": now,", "replace": "return {**latest, \"snapshot\": [], \"reopened_at\": now,"},
    {"id": "F1-4", "file": "arp/domains/stewardiq/vote_season.py", "find": "    if not is_frozen(latest):\n        raise VoteRefused(409, \"Meeting is not frozen\")", "replace": "    if latest is None:\n        raise VoteRefused(409, \"Meeting is not frozen\")"},
    {"id": "F1-5", "file": "arp/domains/stewardiq/vote_season.py", "find": "    if is_frozen(latest):\n        raise VoteRefused(409, \"Meeting is already frozen\")", "replace": "    if False:\n        raise VoteRefused(409, \"Meeting is already frozen\")"},
    {"id": "F2-1", "file": "arp/domains/stewardiq/vote_season.py", "find": "    if row[\"decided_class\"]:\n        raise VoteRefused(409, \"Disagreement class already decided\")", "replace": ""},
    {"id": "F3-1", "file": "arp/domains/stewardiq/vote_season.py", "find": "authors=[row[\"proposed_by\"]] if row else []", "replace": "authors=[]"},
    {"id": "F4-1", "file": "arp/domains/stewardiq/vote_season.py", "find": "\"version\": latest[\"version\"] + 1 if latest else 1,", "replace": "\"version\": latest[\"version\"] if latest else 1,"},
]
# fmt: on
