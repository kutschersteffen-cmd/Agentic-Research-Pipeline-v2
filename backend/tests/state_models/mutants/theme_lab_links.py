"""Planted bugs for tests/state_models/test_theme_lab_links.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "TW11-1", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "rows = ratings_now(run_store, runs, workspace, left_out, links, review)", "replace": "rows = ratings_now(run_store, runs, workspace, left_out, None, review)"},
    {"id": "TW12-1", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": " or entry.get(\"undone\"):", "replace": ":"},
    {"id": "TW12-2", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "undone=row.correction is not None and tier == row.correction.before", "replace": "undone=False"},
    {"id": "TW11-2", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "chosen is None or proven is None or rating.decision is not None or any(", "replace": "chosen is None or proven is None or any("},
]
# fmt: on
