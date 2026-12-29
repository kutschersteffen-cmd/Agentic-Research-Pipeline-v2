"""Planted bugs for tests/state_models/test_calculations.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "C1-1", "file": "arp/domains/argus/projects/results.py", "find": "(shown is None or shown.value is None)", "replace": "True"},
    {"id": "C2-1", "file": "arp/domains/argus/calculations/overlay.py", "find": "if fingerprint(indexed[stored.company_id], reads) == stored.watched and stored.result[\"value\"] is not None:", "replace": "if stored.result[\"value\"] is not None:"},
    {"id": "C3-1", "file": "arp/domains/argus/calculations/store.py", "find": "number = (row.released_version or 0) + 1", "replace": "number = (row.released_version or 0) + 2"},
    {"id": "C4-1", "file": "arp/domains/argus/calculations/store.py", "find": "\"SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))\"", "replace": "\"SELECT 1 WHERE :key IS NOT NULL\""},
    {"id": "C4-2", "file": "arp/domains/argus/calculations/step.py", "find": "{\"project_id\": project_id, \"settings\": settings_patch(settings)}", "replace": "{\"project_id\": project_id + __import__(\"os\").urandom(2).hex(), \"settings\": settings_patch(settings)}"},
]
# fmt: on
