"""Planted bugs for tests/state_models/test_theme_lab_review.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "TW13-1", "file": "arp/domains/rd_lab/theme_builder/reviews.py", "find": "if review.state != \"open\" or workspace_of(self.workspaces, taxonomy).lifecycle_state == \"in_review\":", "replace": "if workspace_of(self.workspaces, taxonomy).lifecycle_state == \"in_review\":", "also": [("            if review.state != \"open\":\n                raise GovernanceError(CHANGED, 409)\n", "")]},
    {"id": "TW13-2", "file": "arp/domains/rd_lab/theme_builder/reviews.py", "find": "raise GovernanceError(f'The review \"{opened.name}\" is still open.', 409)", "replace": "pass", "also": [("raise GovernanceError(f'The review \"{other.name}\" is still open.', 409)", "pass")]},
    {"id": "TW14-1", "file": "arp/domains/rd_lab/theme_builder/reviews.py", "find": "elif any(r.state == \"approved\" for r in doc.reviews):", "replace": "elif False:"},
    {"id": "TW14-2", "file": "arp/domains/rd_lab/theme_builder/ratings.py", "find": "if review is not None and (open_changes := review.undecided()):", "replace": "if False and review is not None and (open_changes := review.undecided()):"},
    {"id": "TW14-3", "file": "arp/domains/rd_lab/theme_builder/reviews.py", "find": "opened.state, opened.approved_at, entry.review_id = \"approved\", entry.approved_at, opened.review_id", "replace": "opened.state, opened.approved_at, _ = \"approved\", entry.approved_at, opened.review_id"},
]
# fmt: on
