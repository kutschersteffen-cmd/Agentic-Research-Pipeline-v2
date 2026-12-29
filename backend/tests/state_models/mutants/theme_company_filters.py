"""Planted bugs for tests/state_models/test_theme_company_filters.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "TW9-1", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "    if workspace.submitted_ratings is not None:\n        return [CompanyRating.model_validate(row) for row in workspace.submitted_ratings]\n    rows =", "replace": "    rows ="},
    {"id": "TW10-1", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "    return [r for r in rows if r.company_id not in left_out]\n", "replace": "    return [r for r in rows if r.company_id not in left_out] if not left_out else [r for r in rows if r.company_id not in left_out][1:]\n"},
]
# fmt: on
