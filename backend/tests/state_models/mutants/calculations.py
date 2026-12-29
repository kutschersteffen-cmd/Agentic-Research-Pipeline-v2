"""Planted bugs for tests/state_models/test_calculations.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "C1-1", "file": "arp/domains/argus/projects/results.py", "find": "(shown is None or shown.value is None)", "replace": "True"},
    {"id": "C2-1", "file": "arp/domains/argus/calculations/overlay.py", "find": "for field_id, year, all_rows, _ in row.watched]) == row.watched:", "replace": "for field_id, year, all_rows, _ in row.watched]) == row.watched or True:"},
    {"id": "C3-1", "file": "arp/domains/argus/calculations/store.py", "find": "number = (row.released_version or 0) + 1", "replace": "number = (row.released_version or 0) + 2"},
    {"id": "C4-1", "file": "arp/domains/argus/calculations/store.py", "find": "\"SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))\"", "replace": "\"SELECT 1 WHERE :key IS NOT NULL\""},
    {"id": "C5-1", "file": "arp/domains/argus/calculations/step.py", "find": "store.cases_in_state([row.calculation_id], \"approved\")", "replace": "store.cases_in_state([row.calculation_id], \"proposed\")"},
    {"id": "C6-1", "file": "arp/domains/argus/calculations/store.py", "find": "_withdraw_proposed(session, calculation_id, company_id, year, author.name)", "replace": "None"},
    {"id": "C6-2", "file": "arp/domains/argus/calculations/store.py", "find": "CalculationCase.state == \"approved\").values(state=\"ended\", decided_by=by.name, decided_at=now))", "replace": "CalculationCase.state == \"nothing\").values(state=\"ended\", decided_by=by.name, decided_at=now))"},
    {"id": "C7-1", "file": "arp/domains/argus/calculations/store.py", "find": "if case.state != wanted:", "replace": "if False:"},
    {"id": "C8-1", "file": "arp/domains/argus/calculations/store.py", "find": "if decision in (\"approve\", \"reject\") and needs_second_person(by.user_id, [case.author_id], by.approves_own):", "replace": "if False:"},
    {"id": "C4-2", "file": "arp/domains/argus/calculations/step.py", "find": "{\"project_id\": project_id, \"settings\": settings_patch(settings)}", "replace": "{\"project_id\": project_id + __import__(\"os\").urandom(2).hex(), \"settings\": settings_patch(settings)}"},
]
# fmt: on
