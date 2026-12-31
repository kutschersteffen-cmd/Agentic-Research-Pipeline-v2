"""Planted bugs for tests/state_models/test_schema_versions.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "SV1-1", "file": "arp/db/fields.py", "find": "replace = not latest.release_flag and not _used_by_a_run(s, latest)", "replace": "replace = not _used_by_a_run(s, latest)"},
    {"id": "SV2-1", "file": "arp/db/fields.py", "find": "replace = not latest.release_flag and not _used_by_a_run(s, latest)", "replace": "replace = not latest.release_flag"},
    {"id": "SV3-1", "file": "arp/db/fields.py", "find": "if filled and (problem := template_problem(schema)):", "replace": "if False:"},
]
# fmt: on
