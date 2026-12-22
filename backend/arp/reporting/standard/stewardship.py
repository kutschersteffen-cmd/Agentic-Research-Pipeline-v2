"""The stewardship report of one year (spec fast-rfp-and-reports, slice 3): engagement issues by theme and milestone,
commitments, and the list of issues. `issues` already holds only the issues of that year, read as of `as_of`."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date

from arp.reporting.standard.content import (
    Chart,
    Label,
    Num,
    ReportContent,
    Section,
    Series,
    Table,
    empty_section,
    said,
)

NOT_RECORDED = "close date not recorded"


@dataclass(frozen=True)
class IssueLine:
    company: str
    theme: str
    opened: date
    closed: bool
    closed_on: date | None  # None on a closed issue: its close date was not recorded
    milestone: str
    verified: int
    waiting: int  # commitments still open and not yet due
    missed: int


def _count(value: int, source: str) -> Num:
    return Num(value, "int", source)


def _overview(issues: list[IssueLine], year: int) -> Section:
    if not issues:
        return empty_section("Overview")
    closed = sum(1 for i in issues if i.closed)
    opened, total = _count(len(issues) - closed, "issues.open"), len(issues)
    shut = _count(closed, "issues.closed")
    all_ = Num(total, "int", "issues.total", parts=(opened, shut))
    return Section("Overview", (said(all_, " engagement issues were active in ", Label(str(year)), ": ", opened, " open and ", shut, " closed."),))


def _by_theme(issues: list[IssueLine]) -> Section:
    if not issues:
        return empty_section("Issues by theme")
    themes = Counter(i.theme for i in issues)
    closed = Counter(i.theme for i in issues if i.closed)
    ranked = sorted(themes.items(), key=lambda kv: (-kv[1], kv[0]))
    rows = tuple(
        (Label(t), _count(n, f"theme.{t}"), _count(n - closed[t], f"theme.{t}.open"), _count(closed[t], f"theme.{t}.closed"))
        for t, n in ranked
    )
    chart = Chart("bar", "Theme", tuple(t for t, _ in ranked), (Series("Issues", tuple(r[1] for r in rows)),))  # type: ignore[arg-type]
    return Section("Issues by theme", table=Table(("Theme", "Issues", "Open", "Closed"), rows), chart=chart)


def _by_milestone(issues: list[IssueLine]) -> Section:
    if not issues:
        return empty_section("Issues by milestone")
    stages = Counter(i.milestone for i in issues)
    rows = tuple((Label(s), _count(n, f"milestone.{s}")) for s, n in sorted(stages.items(), key=lambda kv: (-kv[1], kv[0])))
    return Section("Issues by milestone", table=Table(("Milestone", "Issues"), rows))


def _commitments(issues: list[IssueLine]) -> Section:
    verified, waiting, missed = (sum(getattr(i, k) for i in issues) for k in ("verified", "waiting", "missed"))
    if not (verified or waiting or missed):
        return empty_section("Commitments")
    parts = (_count(verified, "commitments.verified"), _count(waiting, "commitments.open"), _count(missed, "commitments.missed"))
    total = Num(verified + waiting + missed, "int", "commitments.total", parts=parts)
    return Section("Commitments", (said(total, " commitments: ", parts[0], " verified, ", parts[1], " open and ", parts[2], " missed."),))


def _list(issues: list[IssueLine]) -> Section:
    if not issues:
        return empty_section("Issues")
    rows = tuple(
        (Label(i.company), Label(i.theme), Label(i.opened.isoformat()), Label("closed" if i.closed else "open"), Label(i.milestone),
         Label(i.closed_on.isoformat() if i.closed_on else NOT_RECORDED if i.closed else ""))
        for i in sorted(issues, key=lambda i: (i.company, i.opened, i.theme))
    )
    return Section("Issues", table=Table(("Company", "Theme", "Opened", "Status", "Milestone", "Closed on"), rows))


def build(year: int, as_of: date, issues: list[IssueLine]) -> ReportContent:
    sections = (_overview(issues, year), _by_theme(issues), _by_milestone(issues), _commitments(issues), _list(issues))
    return ReportContent(f"Stewardship report {year}", "Engagements and commitments", as_of, sections)
