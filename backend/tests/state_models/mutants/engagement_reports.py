"""Planted bugs for tests/state_models/test_engagement_reports.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "R1-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if report.state != state:", "replace": "    if False:"},
    {"id": "R2-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if points:\n", "replace": "    if False:\n"},
    {"id": "R3-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    return [*report.authors, *({by} - {*report.authors})]", "replace": "    return report.authors"},
    {"id": "R4-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if report.code.signature:\n", "replace": "    if False:\n"},
    {"id": "R4-2", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if report.state != \"approved\":\n        raise DeskError(409, \"Only an approved report is signed.\")", "replace": "    if False:\n        raise DeskError(409, \"Only an approved report is signed.\")"},
    {"id": "R5-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if key not in to_draft(report):\n        return report\n    drafted", "replace": "    drafted"},
    {"id": "R5-2", "file": "arp/domains/stewardiq/desk/uk_code.py", "find": "{\"checked\": True}) if k in texts else d", "replace": "{\"checked\": False}) if k in texts else d"},
    {"id": "R6-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "if s.key in asked_of or not (texts[s.key]", "replace": "if not (texts[s.key]"},
    {"id": "R7-1", "file": "arp/domains/stewardiq/desk/reports.py", "find": "if not report or report.job is None or report.job.run_id != run_id:", "replace": "if not report:"},
    {"id": "R8-1", "file": "arp/domains/stewardiq/desk/reports.py", "find": "document.begin_draft(self._idle(r, WRITING), version", "replace": "document.begin_draft(r, version"},
    {"id": "R9-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "quote=last.text)], from_last=True)", "replace": "quote=last.text)], from_last=True, checked=True)"},
]
# fmt: on
