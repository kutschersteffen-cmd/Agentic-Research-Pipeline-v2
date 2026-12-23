"""Planted bugs for tests/state_models/test_policy_versions.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "PV1-1", "file": "arp/stewardship/config_store.py", "find": "select(func.max(Version.version)).where(Version.policy_id == policy_id)) or 0) + 1", "replace": "select(func.max(Version.version)).where(Version.policy_id == policy_id)) or 0) + 0"},
    {"id": "PV2-1", "file": "arp/stewardship/config_store.py", "find": ".order_by(Activation.id.desc()).limit(1)) or 0", "replace": ".order_by(Activation.id).limit(1)) or 0"},
    {"id": "PV3-1", "file": "arp/stewardship/config_store.py", "find": "if version > 0 and not approves_own and created_by.strip().lower() == approved_by.strip().lower():", "replace": "if False:"},
    {"id": "PV4-1", "file": "arp/stewardship/config_store.py", "find": "voting_rules_tests.gate_message(content) or voting_backtest.gate_message(self.dsn, version)", "replace": "voting_backtest.gate_message(self.dsn, version)"},
    {"id": "PV5-1", "file": "arp/stewardship/config_store.py", "find": "voting_rules_tests.gate_message(content) or voting_backtest.gate_message(self.dsn, version)", "replace": "voting_rules_tests.gate_message(content)"},
    {"id": "PV5-2", "file": "arp/stewardship/voting_backtest.py", "find": "if doc[\"status\"] == \"done\" and total.get(\"items\", 0) >= 1 and not total.get(\"conflicts\"):", "replace": "if doc[\"status\"] == \"done\" and not total.get(\"conflicts\"):"},
    {"id": "PV5-3", "file": "arp/stewardship/voting_backtest.py", "find": "if doc[\"status\"] == \"done\" and total.get(\"items\", 0) >= 1 and not total.get(\"conflicts\"):", "replace": "if doc[\"status\"] == \"done\" and total.get(\"items\", 0) >= 1:"},
]
# fmt: on
