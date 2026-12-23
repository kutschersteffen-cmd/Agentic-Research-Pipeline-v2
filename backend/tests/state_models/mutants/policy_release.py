"""Planted bugs for tests/state_models/test_policy_release.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "VP1-1", "file": "arp/stewardship/config_store.py", "find": "if refusal := voting_policies.gate_message(self.dsn, content, version):", "replace": "if refusal := None:"},
    {"id": "VP2-1", "file": "arp/stewardship/voting_policies.py", "find": "    if not _releases(dsn).put_if_absent(str(version), {", "replace": "    if _releases(dsn).put(str(version), {"},
    {"id": "VP3-1", "file": "arp/stewardship/voting_policies.py", "find": "not _releases(dsn).exists(str(version))", "replace": "not _releases(dsn).list_keys()"},
]
# fmt: on
