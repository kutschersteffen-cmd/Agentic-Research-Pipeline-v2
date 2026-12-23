"""Planted bugs for tests/state_models/test_case_study.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "C1-1", "file": "arp/domains/stewardiq/case_studies/document.py", "find": "    out[\"released\"][slot_of(anonymous)] = None", "replace": "    out[\"released\"] = dict.fromkeys(SLOTS)"},
    {"id": "C1-2", "file": "arp/domains/stewardiq/case_studies/document.py", "find": "    out[\"version\"] += 1\n    return out", "replace": "    out[\"version\"] += 1\n    out[\"released\"] = dict.fromkeys(SLOTS)\n    return out"},
    {"id": "C2-1", "file": "arp/domains/stewardiq/case_studies/document.py", "find": "check_approval(authors=authors(doc),", "replace": "check_approval(authors=[],"},
    {"id": "C2-2", "file": "arp/domains/stewardiq/case_studies/document.py", "find": "([doc[\"figure\"][\"authors\"]] if doc[\"figure\"] else [])", "replace": "[]"},
    {"id": "C2-3", "file": "arp/domains/stewardiq/case_studies/document.py", "find": "return people if user in people else [*people, user]", "replace": "return people if people else [user]"},
]
# fmt: on
