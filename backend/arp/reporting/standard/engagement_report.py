"""A report of the Engagement Desk as a file (spec engagement-desk, slice 8)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from arp.reporting.standard.company_stewardship import _lines
from arp.reporting.standard.content import Cell, Label, Num, Quoted, ReportContent, Section, Table, said

DRAFT = "Draft"
MISSING = Label("Not recorded")
SOURCE = "engagement record"
_PILLARS = {"E": "Environment", "S": "Social", "G": "Governance", "none": "Without a pillar"}


def engagement_report(report, today: date) -> ReportContent:
    """`report` is the `DeskReport` of the desk; reporting does not import the domain."""
    texts = {s.key: Section(s.title, tuple(line for text in s.text.splitlines() for line in _lines(text)) or (said("Not written yet."),)) for s in report.sections}
    sections = _in_parts(report.code.sections, texts) if report.code else texts.values()
    figures = Section("Figures", table=Table(("Figure", "Value"), tuple(_figures(report.figures)), (4.5, 1.5)))
    return ReportContent(report.title, *subtitle_and_day(report, today), (*sections, figures, *(_case(c) for c in report.case_studies), *_signed(report.code)), running_text=True)


def _in_parts(groups, texts: dict[str, Section]):
    for group in groups:
        yield Section(group.title)
        yield from (replace(texts[key], part=True) for key in group.parts)


def _signed(code):
    if code and (s := code.signature):
        day = f"{s.approved_on.day} {s.approved_on:%B %Y}"
        yield Section("Approval", (said(Label(f"Approved by {s.body} on {day} and signed by {s.name}, {s.role}.")),))


def subtitle_and_day(report, today: date) -> tuple[str, date]:
    subtitle = f"{DRAFT}. For {report.audience}." if report.state != "approved" else f"For {report.audience}."
    return subtitle, date.fromisoformat(report.approved_at[:10]) if report.approved_at else today


def _figures(f):
    share = f.with_goal_and_contacts
    yield Label("Companies engaged"), _count(f.entities)
    yield Label("Engagements"), _count(f.engagements)
    for pillar, name in _PILLARS.items():
        yield Label(f"Engagements, {name}"), _count(f.by_pillar.get(pillar))
    yield Label("Engagements with a goal and more than one contact"), _count(share.n)
    yield Label("Their share of all engagements"), MISSING if share.pct is None else Num(share.pct, "pct1", SOURCE)
    for step, n in f.steps.items():
        yield Label(f"Reached: {step}"), _count(n)
    yield Label("Escalated"), _count(f.escalated)
    yield Label("Goals reached"), _count(f.goals_reached)


def _count(n: int | None) -> Cell:
    return MISSING if n is None else Num(n, "int", SOURCE)


def _case(case) -> Section:
    c = case.content
    timeline = tuple((Label(e["date"]), Quoted(e["text"], SOURCE)) for e in c["timeline"])
    lines = tuple(line for part, name in (("reason", "Reason"), ("goal", "Goal"), ("result", "Result"), ("next_step", "Next step"))
                  for line in _lines(c[part], name))
    return Section(f"Case study: {case.company}", lines, Table(("Date", "What we did"), timeline, (1.2, 4.8)) if timeline else None)
