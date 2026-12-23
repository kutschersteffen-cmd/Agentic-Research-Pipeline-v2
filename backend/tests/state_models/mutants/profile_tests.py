"""Planted bugs for tests/state_models/test_profile_tests.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "PT1-1", "file": "arp/argus_bench/profile_test.py", "find": "if test.status != \"running\":", "replace": "if False:"},
    {"id": "PT2-1", "file": "arp/argus_bench/profile_test.py", "find": "if cur is not None and ProfileTest.model_validate(cur).status == \"running\":", "replace": "if False:"},
    {"id": "PT3-1", "file": "arp/argus_bench/profile_test.py", "find": "if cur is None:\n                raise _Dropped", "replace": "if cur is None:\n                cur = {\"profile\": name, \"status\": \"running\", \"started_at\": started_at}"},
    {"id": "PT4-1", "file": "arp/argus_bench/profile_test.py", "find": "INTERRUPTED = \"The test was interrupted.\"", "replace": "INTERRUPTED = \"interrupted\""},
    {"id": "PT4-2", "file": "arp/argus_bench/profile_test.py", "find": "if cur is not None and ProfileTest.model_validate(cur).status == \"running\":", "replace": "if cur is not None and ProfileTest.model_validate(cur).status != \"failed\":"},
    {"id": "PT5-1", "file": "arp/argus_bench/profile_test.py", "find": "if test.started_at != started_at:", "replace": "if False:"},
    {"id": "PT5-2", "file": "arp/argus_bench/profile_test.py", "find": "\"status\": \"failed\" if error else \"done\"", "replace": "\"status\": \"done\""},
]
# fmt: on
