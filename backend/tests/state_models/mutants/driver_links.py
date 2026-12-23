"""Planted bugs for tests/state_models/test_driver_links.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "D1-1", "file": "arp/domains/rd_lab/theme_graph_review.py", "find": "if status == \"rejected\" or status == _RESULT_STATUS[decision]:", "replace": "if status == _RESULT_STATUS[decision]:"},
    {"id": "D2-1", "file": "arp/domains/rd_lab/drivers.py", "find": "        if _live_link(session, driver_id, body):\n            raise Conflict(\"link exists\")\n        session.add(row)\n        try:\n            session.flush()\n        except IntegrityError as e:  # the same link proposed a moment after our check\n            raise Conflict(\"link exists\") from e\n", "replace": "        session.add(row)\n        session.flush()\n"},
    {"id": "D3-1", "file": "arp/domains/rd_lab/drivers.py", "find": "if own and not approves_own:", "replace": "if False:"},
]
# fmt: on
