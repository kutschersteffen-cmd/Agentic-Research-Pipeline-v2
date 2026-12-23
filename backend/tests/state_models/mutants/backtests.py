"""Planted bugs for tests/state_models/test_backtests.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "BT1-1", "file": "arp/stewardship/voting_backtest.py", "find": "return _move(dsn, backtest_id, (\"running\",), {\"status\": \"done\", \"result\": result}, namespace)", "replace": "return _move(dsn, backtest_id, (\"running\", \"done\"), {\"status\": \"done\", \"result\": result}, namespace)"},
    {"id": "BT2-1", "file": "arp/stewardship/voting_backtest.py", "find": "_move(dsn, backtest_id, (\"queued\", \"running\"), {\"status\": \"running\"}, namespace)", "replace": "_move(dsn, backtest_id, (\"queued\", \"running\", \"failed\"), {\"status\": \"running\"}, namespace)"},
]
# fmt: on
