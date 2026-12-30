"""Planted bugs for tests/state_models/test_engagement_reports.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "R1-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if report.state != state:", "replace": "    if False:"},
    {"id": "R2-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if points:\n", "replace": "    if False:\n"},
    {"id": "R3-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "return _next(report, texts=written, authors=[*report.authors, *({by} - {*report.authors})],", "replace": "return _next(report, texts=written, authors=report.authors,"},
    {"id": "R4-1", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if report.code.signature:\n", "replace": "    if False:\n"},
    {"id": "R4-2", "file": "arp/domains/stewardiq/desk/report_document.py", "find": "    if report.state != \"approved\":\n        raise DeskError(409, \"Only an approved report is signed.\")", "replace": "    if False:\n        raise DeskError(409, \"Only an approved report is signed.\")"},
]
# fmt: on
