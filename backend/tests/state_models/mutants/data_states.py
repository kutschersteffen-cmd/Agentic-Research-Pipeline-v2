"""Planted bugs for tests/state_models/test_data_states.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "DS1-1", "file": "arp/domains/data_hub/states/steps.py", "find": '        state = _in(session, state_id, "collecting")\n        _refuse_while_sent(session)', "replace": '        state = _in(session, state_id, "collecting")'},
    {"id": "DS2-1", "file": "arp/domains/data_hub/states/steps.py", "find": "undo(session, state.change_id, by, keep_inserted=KEPT)", "replace": "pass"},
    {"id": "DS3-1", "file": "arp/domains/data_hub/states/loads.py", "find": '        raise Refused(f"{name} is already sent. Take it back first.")', "replace": "        return load, state"},
    {"id": "DS4-1", "file": "arp/domains/data_hub/states/steps.py", "find": "if author and needs_second_person(by.user_id, [author.user_id], by.approves_own):", "replace": "if False:"},
    {"id": "DS5-1", "file": "arp/domains/data_hub/states/steps.py", "find": "    if points.stopping:", "replace": "    if False:"},
    {"id": "DS6-1", "file": "arp/domains/data_hub/states/steps.py", "find": 'state = _in(session, state_id, "waiting", "scheduled", "failed")', "replace": 'state = _in(session, state_id, "waiting", "scheduled")'},
    {"id": "DS7-1", "file": "arp/domains/data_hub/states/steps.py", "find": '        if state.status == "applying":', "replace": "        if False:"},
]
# fmt: on
