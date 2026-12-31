"""Planted bugs for tests/state_models/test_theme_company_filters.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "TW9-1", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "ratings=[r.model_dump(mode=\"json\") for r in rows], values_copy=values_copy)", "replace": "ratings=[r.model_dump(mode=\"json\") for r in rows[1:]], values_copy=values_copy)"},
    {"id": "TW10-1", "file": "arp/domains/rd_lab/theme_builder/applied.py", "find": " and c.company_id not in here]", "replace": "]"},
]
# fmt: on
