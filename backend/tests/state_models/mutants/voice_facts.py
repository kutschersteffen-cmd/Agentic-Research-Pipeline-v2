"""Planted bugs for tests/state_models/test_voice_facts.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "VF1-1", "file": "arp/domains/stewardiq/voice/facts.py", "find": "    if facts.in_use(kind):", "replace": "    if False:"},
    {"id": "VF2-1", "file": "arp/domains/stewardiq/voice/facts.py", "find": "if r[\"kind\"] == kind and not r[\"excluded\"]", "replace": "if r[\"kind\"] == kind"},
    {"id": "VF2-2", "file": "arp/domains/stewardiq/voice/goals.py", "find": "if r.kind == kind and not r.excluded", "replace": "if r.kind == kind"},
    {"id": "VF3-1", "file": "arp/domains/stewardiq/voice/facts.py", "find": "        if facts.version != version:", "replace": "        if False:"},
    {"id": "VF3-2", "file": "arp/domains/stewardiq/voice/facts.py", "find": "        facts.version += 1", "replace": "        facts.version += 2"},
]
# fmt: on
