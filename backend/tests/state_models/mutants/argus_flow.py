"""Planted bugs for tests/state_models/test_argus_flow.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "AF1-1", "file": "arp/argus/flows.py", "find": "            return flow.model_dump(mode=\"json\")\n\n        try:", "replace": "            return flow.model_dump(mode=\"json\", exclude={\"decisions\"})\n\n        try:"},
    {"id": "AF2-1", "file": "arp/argus/flows.py", "find": "return not (flow.run_id or in_use)", "replace": "return not in_use"},
    {"id": "AF3-1", "file": "arp/argus/flows.py", "find": "in_use = flow.companies or flow.step > 1 if only_empty else is_starting(flow)", "replace": "in_use = False if only_empty else is_starting(flow)"},
    {"id": "AF4-1", "file": "arp/argus/flows.py", "find": "return flow.starting and datetime.now(UTC) - began < timedelta(seconds=60)", "replace": "return flow.starting"},
    {"id": "AF5-1", "file": "arp/argus/flows.py", "find": "if payload is None:\n                raise _NoSuchFlow", "replace": "if payload is None:\n                payload = {\"flow_id\": key, \"created_at\": now_iso(), \"updated_at\": now_iso(), \"started_by\": \"x\", \"started_by_name\": \"x\"}"},
    {"id": "AF6-1", "file": "arp/argus/flows.py", "find": "return self._repo.delete_if(key, may_go)", "replace": "return self._repo.exists(key) and may_go(self._repo.get(key))"},
]
# fmt: on
