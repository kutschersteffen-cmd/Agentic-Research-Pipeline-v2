"""Planted bugs for tests/state_models/test_involvement.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "V1-1", "file": "arp/domains/argus/involvement/review.py", "find": "[*(old[\"confirmations\"] if old else []), confirmed.model_dump", "replace": "[confirmed.model_dump"},
    {"id": "V1-2", "file": "arp/domains/argus/involvement/review.py", "find": "(seen.verdict, seen.rules_version, seen.evidence_version) != (now.verdict, rules.version, version)", "replace": "seen.verdict != now.verdict"},
    {"id": "V2-1", "file": "arp/domains/argus/involvement/merge.py", "find": "i.kind == \"analyst\" or (", "replace": "("},
    {"id": "V3-1", "file": "arp/domains/argus/involvement/merge.py", "find": "rejected.get(_key(i))", "replace": "None"},
    {"id": "V3-2", "file": "arp/domains/argus/involvement/merge.py", "find": " or (i.rejected_by and _key(i) not in found)", "replace": ""},
    {"id": "V4-2", "file": "arp/domains/argus/involvement/verdict.py", "find": "i.activity == activity.id and not i.rejected_by]", "replace": "i.activity == activity.id and i.rejected_by]"},
    {"id": "V4-1", "file": "arp/domains/argus/involvement/verdict.py", "find": "if signs := _signs(items, rules):", "replace": "if (signs := _signs(items, rules)) and False:"},
    {"id": "V4-3", "file": "arp/domains/argus/involvement/verdict.py", "find": "if answer == \"denied\" and rejections and all(rejections):", "replace": "if False:"},
    {"id": "V4-4", "file": "arp/domains/argus/involvement/verdict.py", "find": "    if to_settle:\n", "replace": "    if outdated:\n"},
    {"id": "V5-1", "file": "arp/domains/argus/involvement/collect.py", "find": "if has_active_job(dsn, JOB, \"company_id\", str(company_id)):", "replace": "if False:"},
    {"id": "V6-1", "file": "arp/domains/argus/involvement/collect.py", "find": "if old is not None:", "replace": "if False:"},
    {"id": "V6-2", "file": "arp/domains/argus/involvement/collect.py", "find": "f\"{key}:{version}\", lambda _: old", "replace": "f\"{key}:{version}\", lambda _: joined(old)"},
]
# fmt: on
