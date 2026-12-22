"""Compiling the deterministic E7 case study text of a closed engagement."""

from __future__ import annotations

from collections import Counter

from arp.schemas.engagement import (
    CommitmentStatus,
    EngagementRecord,
    IssueStatus,
)
from arp.stewardship.style import check

CLOSED = (IssueStatus.RESOLVED, IssueStatus.CLOSED)


def _w(s: str) -> str:
    return s.replace("_", " ")


def _day(iso: str) -> str:
    return iso[:10]


def case_study(record: EngagementRecord, issue_id: str, blocklist: dict) -> dict:
    """E7: a case study compiled from the records of a closed engagement."""
    issue = next((i for i in record.issues if i.issue_id == issue_id), None)
    if issue is None:
        raise KeyError(issue_id)
    if issue.status not in CLOSED:
        raise ValueError("Case studies are drafted only for closed engagements")
    steps = [f"{_day(t.changed_at)}: {_w(t.stage.value)} (decided by {t.decided_by})" for t in issue.escalation_history]
    top = issue.escalation_history[-1].stage.value if issue.escalation_history else issue.escalation_stage.value
    contacts = Counter(
        f"{c.type.value}{' (' + _w(c.interaction_type.value) + ')' if c.interaction_type else ''}"
        for c in issue.correspondence
        if not c.summary.startswith("Outcome (")
    )
    logged = next((c.summary for c in reversed(issue.correspondence) if c.summary.startswith("Outcome (")), None)
    outcome = f"{issue.status.value.capitalize()}: {logged.split('): ', 1)[1]}" if logged else f"Closed as {issue.status.value}."
    kept = [c for c in issue.commitments if c.status == CommitmentStatus.VERIFIED]
    missed = [c for c in issue.commitments if c.status == CommitmentStatus.MISSED]
    paragraphs = [
        f"{record.name}: {_w(issue.theme)}",
        f"Why we engaged. Opened on {_day(issue.opened_at)} ({_w(issue.source.value)})"
        + (f": {issue.source_detail}." if issue.source_detail else "."),
        "What we did. "
        + (", ".join(f"{n} {k}" for k, n in sorted(contacts.items())) + "." if contacts else "No outreach logged.")
        + f" Highest escalation step: {_w(top)}.",
        ("Escalation steps. " + "; ".join(steps) + ".") if steps else "Escalation steps. None beyond private engagement.",
        "Commitments. "
        + (f"Kept: {'; '.join(c.text for c in kept)}. " if kept else "")
        + (f"Missed: {'; '.join(c.text for c in missed)}. " if missed else "")
        + ("None recorded." if not kept and not missed else ""),
        f"Outcome. {outcome}",
    ]
    text = "\n\n".join(paragraphs)
    return {
        "company_id": record.company_id,
        "company": record.name,
        "issue_id": issue_id,
        "theme": issue.theme,
        "status": issue.status.value,
        "text": text,
        "style_flags": check(text, blocklist),
        "provenance": "Compiled from the engagement record (escalation history, correspondence, commitments); no model-written text.",
    }
