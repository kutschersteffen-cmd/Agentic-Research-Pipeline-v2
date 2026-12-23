"""Planted bugs for tests/state_models/test_theme_workspace.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "TW1-1", "file": "arp/domains/rd_lab/workspace_store.py", "find": "return ThemeWorkspace.model_validate(raw)", "replace": "return ThemeWorkspace.model_validate({**raw, \"thesis_text\": \"\"})"},
    {"id": "TW2-1", "file": "arp/domains/rd_lab/workspace_store.py", "find": "if current_version != update.expected_version:", "replace": "if False:"},
    {"id": "TW3-1", "file": "arp/domains/rd_lab/workspace_store.py", "find": "version=current_version + 1,", "replace": "version=1,"},
    {"id": "TW4-1", "file": "arp/domains/rd_lab/workspace_store.py", "find": "raw = self._repo.get(taxonomy_id)", "replace": "raw = self._repo.get(taxonomy_id) or self._repo.get(taxonomy_id.replace(\"tax_b\", \"tax_a\"))"},
    {"id": "TW5-1", "file": "arp/domains/rd_lab/workspace_store.py", "find": "update.model_dump(exclude={\"expected_version\"})", "replace": "update.model_dump(exclude={\"expected_version\", \"scope_overrides\"})"},
]
# fmt: on
