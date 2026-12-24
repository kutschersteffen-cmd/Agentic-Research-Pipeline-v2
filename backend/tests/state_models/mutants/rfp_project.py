"""Planted bugs for tests/state_models/test_rfp_project.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "F1-6", "file": "arp/rfp/store.py", "find": "if q is not None and q.status == DRAFTED and (q.answer, q.flags) == read:", "replace": "if q is not None:"},
    {"id": "F1-7", "file": "arp/rfp/store.py", "find": "for q in s.scalars(_of_project(project_id, NO_SOURCE, only_ids).with_for_update()):", "replace": "for q in s.scalars(select(m.RfpQuestion).where(m.RfpQuestion.project_id == project_id)):"},
    {"id": "F2-3", "file": "arp/rfp/store.py", "find": "        except Exception:  # noqa: BLE001 - the answer and its flag stay\n            return", "replace": "        except Exception:  # noqa: BLE001\n            found = type(\"Found\", (), {\"unsupported\": [], \"unanswered\": []})()"},
    {"id": "F2-4", "file": "arp/api/routers/rfp.py", "find": "        q.status = LEFT_BLANK\n", "replace": "        q.status = LEFT_BLANK\n        q.flags = []\n"},
    {"id": "F3-2", "file": "arp/rfp/detect.py", "find": "            return [q for q in out.questions if q.location in own or q.location not in layout.order]", "replace": "            return list(out.questions)"},
    {"id": "F3-3", "file": "arp/rfp/detect.py", "find": "if not_read and not_read[-1][1] == a else", "replace": "if not_read else"},
    {"id": "F3-4", "file": "arp/rfp/detect.py", "find": "if q.location in kept or q.location in taken or q.answer_location in taken:", "replace": "if q.location in kept or q.location in taken:"},
    {"id": "F3-5", "file": "arp/rfp/store.py", "find": "only_ids=added_ids if only_new else None, notes=notes)", "replace": "only_ids=None, notes=notes)"},
    {"id": "F3-6", "file": "arp/rfp/store.py", "find": "ranges = [(r[\"first\"], r[\"last\"]) for r in notes.get().get(\"not_checked\", [])] or None", "replace": "ranges = None"},
    {"id": "F5-1", "file": "arp/rfp/store.py", "find": "    if not_library(q.sources):\n        q.sources", "replace": "    if False:\n        q.sources"},
    {"id": "F5-2", "file": "arp/rfp/store.py", "find": "def not_library(sources: list[dict]) -> bool:", "replace": "def not_library(sources: list[dict]) -> bool:\n    return False"},
    {"id": "F4-1", "file": "arp/api/routers/rfp.py", "find": "        if cases.gone(q.sources):\n            raise HTTPException(409, cases.GONE)\n", "replace": ""},
    {"id": "F4-3", "file": "arp/api/routers/rfp.py", "find": "if cs is None or cs.content_sha256 != body.content_sha256:", "replace": "if cs is None:"},
    {"id": "F4-2", "file": "arp/rfp/case_studies.py", "find": "def gone(sources: list[dict]) -> bool:", "replace": "def gone(sources: list[dict]) -> bool:\n    return False"},
]
# fmt: on
