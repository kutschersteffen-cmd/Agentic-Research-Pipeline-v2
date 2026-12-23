"""The five columns of a run's progress, each with the graph nodes that belong to it."""

from __future__ import annotations

# The five stages of a company, each with the graph nodes that belong to it (arp.extraction.steps.STEP_INFO).
STAGES = (
    ("read", ("identity", "content_search", "document_mgmt", "parse_index")),
    ("find", ("try_tagged", "gather_evidence")),
    ("extract", ("extract", "answer", "finalize_no_evidence")),
    ("check", ("verify", "adjudicate", "finalize_answer_error")),
    ("combine", ("aggregate", "company", "rules")),
)
