"""Planted bugs for tests/state_models/test_data_changes.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "J1-2", "file": "arp/db/companies.py", "find": "    moved = move_rows(session, keep, drop)", "replace": "    moved = Counter()"},
    {"id": "J2-2", "file": "arp/db/change_journal.py", "find": "if change.undone_at is not None:", "replace": "if False:"},
    {"id": "J3-2", "file": "arp/db/change_journal.py", "find": "            _insert_again(session, table, ids)", "replace": "            pass"},
]
# fmt: on
