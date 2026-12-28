"""Planted bugs for tests/state_models/test_research_folders.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "RF1-1", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "    if record.based_on != _versions_before(folder, step):\n        return \"outdated\"\n", "replace": ""},
    {"id": "RF1-2", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "    if blocking is not None:\n", "replace": "    if blocking is not None and state_of(folder, blocking) == \"empty\":\n"},
    {"id": "RF2-1", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "    if expected_version != current:\n", "replace": "    if expected_version > current:\n"},
    {"id": "RF3-1", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "        raise NotNow(\"the agent is already working on this folder\")\n", "replace": "        pass\n"},
    {"id": "RF3-2", "file": "arp/domains/rd_lab/research_folder/store.py", "find": "            if folder.run and folder.run.state == \"running\":\n", "replace": "            if folder.run:\n"},
    {"id": "RF4-1", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "        if record and record.based_on[\"question\"] == before:\n", "replace": "        if record:\n"},
    {"id": "RF5-1", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "decisions=folder.watch.decisions if folder.watch else [])", "replace": "decisions=[])"},
    {"id": "RF5-2", "file": "arp/domains/rd_lab/research_folder/folder.py", "find": "update={\"version\": record.version + 1, \"approval\": None}", "replace": "update={\"version\": record.version + 1}"},
]
# fmt: on
