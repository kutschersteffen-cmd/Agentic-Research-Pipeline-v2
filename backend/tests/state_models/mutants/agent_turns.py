"""Planted bugs for tests/state_models/test_agent_turns.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "T1-1", "file": "arp/agent/router.py", "find": ", Turn.body[\"status\"].astext == \"running\")\n", "replace": ")\n"},
    {"id": "T2-1", "file": "arp/agent/router.py", "find": "\"AND t.created_at < now() - make_interval(mins => :age) \"", "replace": "\"AND t.created_at > now() - make_interval(mins => :age) \""},
    {"id": "T2-2", "file": "arp/agent/router.py", "find": "t.body->>'route' IN ({routes})", "replace": "t.body->>'route' NOT IN ({routes})"},
    {"id": "T3-1", "file": "arp/api/routers/agent.py", "find": "            if proposal.get(\"state\") is None:\n", "replace": "            if True:\n"},
    {"id": "T3-2", "file": "arp/api/routers/agent.py", "find": "body[\"proposal\"] = {**proposal, **pressed, \"pressed_by\": principal.name}", "replace": "body[\"proposal\"] = proposal"},
]
# fmt: on
