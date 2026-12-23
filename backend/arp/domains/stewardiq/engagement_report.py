"""Which engagement issues a stewardship report of one year shows, and how each stood at its end (spec
fast-rfp-and-reports, slice 3). Takes the records and the close dates as arguments, so it needs no database."""

from __future__ import annotations

from datetime import UTC, date, datetime

from arp.reporting.standard.stewardship import IssueLine
from arp.schemas.engagement import CommitmentStatus, EngagementIssue, EngagementRecord, IssueStatus, MilestoneStage

_CLOSED = (IssueStatus.RESOLVED, IssueStatus.CLOSED)


def _day(text: str | None) -> date | None:
    """The calendar day (UTC) of an ISO date or timestamp."""
    if not text:
        return None
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (moment.astimezone(UTC) if moment.tzinfo else moment).date()


def _words(value: str) -> str:
    return value.replace("_", " ")


def milestone_on(issue: EngagementIssue, day: date) -> MilestoneStage:
    """The stage after the last move on or before `day`; the first stage when there was none yet."""
    if not issue.milestone_history:
        return issue.milestone_stage
    before = [t for t in issue.milestone_history if (d := _day(t.changed_at)) is not None and d <= day]
    return max(before, key=lambda t: t.changed_at).stage if before else MilestoneStage.IDENTIFIED


def _commitment_counts(issue: EngagementIssue, day: date) -> tuple[int, int, int]:
    """Verified, still open and not yet due, missed (status missed, or open with a target date that has passed)."""
    verified = waiting = missed = 0
    for c in issue.commitments:
        made = _day(c.made_at)
        if made is not None and made > day:
            continue
        target = _day(c.target_date)
        if c.status == CommitmentStatus.VERIFIED:
            verified += 1
        elif c.status == CommitmentStatus.MISSED or (target is not None and target < day):
            missed += 1
        else:
            waiting += 1
    return verified, waiting, missed


def _line(company: str, issue: EngagementIssue, as_of: date, closed_on: date | None) -> IssueLine:
    closed = issue.status in _CLOSED and (closed_on is None or closed_on <= as_of)
    verified, waiting, missed = _commitment_counts(issue, as_of)
    return IssueLine(
        company=company, theme=_words(issue.theme), opened=_day(issue.opened_at) or as_of, closed=closed,
        closed_on=closed_on if closed else None, milestone=_words(milestone_on(issue, as_of).value),
        verified=verified, waiting=waiting, missed=missed)


def issue_lines(records: list[EngagementRecord], closed_at: dict[str, datetime], year: int, today: date) -> tuple[date, list[IssueLine]]:
    """The date the report is as of (the end of the year, or today within it) and the lines of the issues opened on or
    before 31 December of `year` that were not closed before 1 January. An issue closed without a recorded close date
    counts as closed from its opening year on."""
    as_of = min(today, date(year, 12, 31))
    lines = []
    for record in records:
        for issue in record.issues:
            opened = _day(issue.opened_at)
            when = closed_at.get(issue.issue_id)
            closed_on = _day(when.isoformat()) if when else None
            if opened is not None and opened > date(year, 12, 31):
                continue
            if issue.status in _CLOSED and closed_on is not None and closed_on < date(year, 1, 1):
                continue
            lines.append(_line(record.name, issue, as_of, closed_on))
    return as_of, lines
