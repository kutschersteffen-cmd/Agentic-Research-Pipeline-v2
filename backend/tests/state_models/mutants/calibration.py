"""Planted bugs for tests/state_models/test_calibration.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "K2-1", "file": "arp/domains/argus/projects/calibration.py", "find": "               and not has_active_job(dsn, KIND, \"calibration_id\", cid))", "replace": "               and True)"},
    {"id": "K2-2", "file": "arp/domains/argus/projects/calibration.py", "find": "datetime.fromisoformat(doc[\"started_at\"]) < cutoff", "replace": "datetime.fromisoformat(doc[\"started_at\"]) > cutoff"},
    {"id": "K1-1", "file": "arp/domains/argus/projects/calibration.py", "find": "    cid = new_id(\"cal\")\n", "replace": "    cid = new_id(\"cal\")\n    store.update_project(project_id, \"x\", review=store.ReviewRules(sample_pct=1))\n"},
]
# fmt: on
