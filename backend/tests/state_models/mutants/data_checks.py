"""Planted bugs for tests/state_models/test_data_checks.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "DC1-1", "file": "arp/domains/data_hub/checks/run.py", "find": "if conn.execute(text(_ACTIVE)).scalar_one():\n                return False", "replace": "if False:\n                return False"},
    {"id": "DC1-2", "file": "arp/domains/data_hub/checks/run.py", "find": "status in ('queued', 'running'))\"", "replace": "status in ('queued'))\""},
    {"id": "DC1-3", "file": "arp/domains/data_hub/checks/run.py", "find": "        conn.execute(_LOCK)\n", "replace": ""},
    {"id": "DC1-4", "file": "arp/domains/data_hub/states/steps.py", "find": "    try:\n        start_check(dsn)", "replace": "    try:\n        enqueue(dsn, \"data_check\", {})"},
    {"id": "DC1-5", "file": "arp/domains/data_hub/checks/run.py", "find": "    return False if since else start_check(dsn)", "replace": "    return start_check(dsn)"},
    {"id": "DC2-1", "file": "arp/domains/data_hub/checks/run.py", "find": "    results = check_ontology(dsn, examples=0,", "replace": "    store.keep_result(dsn, {\"at\": \"x\", \"took_s\": 0, \"rules\": {}})\n    results = check_ontology(dsn, examples=0,"},
    {"id": "DC2-2", "file": "arp/domains/data_hub/checks/store.py", "find": "\"before\": old[\"last\"] if old else None", "replace": "\"before\": None"},
]
# fmt: on
