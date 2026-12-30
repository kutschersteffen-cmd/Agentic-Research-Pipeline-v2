"""A report of the Engagement Desk as a file (spec engagement-desk, slice 8)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from types import MappingProxyType

from arp.reporting.standard.company_stewardship import _lines
from arp.reporting.standard.content import Cell, Label, Num, Picture, Quoted, ReportContent, Section, Table, said

DRAFT = "Draft"
MISSING = Label("Not recorded")
SOURCE = "engagement record"
_NOT_WRITTEN = said("Not written yet.")
_PROPONENTS = {"issuer": "the management", "shareholder": "shareholders"}
_RESULTS = {"passed": "Passed", "not_passed": "Not passed", "withdrawn": "Withdrawn"}
_WIDEST, _TALLEST = 6.0, 7.5  # inches a chart takes on a page
_PIXELS = 192  # to an inch: the browser draws at twice the size
_PILLARS = {"E": "Environment", "S": "Social", "G": "Governance", "none": "Without a pillar"}


def engagement_report(report, today: date, pictures=MappingProxyType({})) -> ReportContent:
    """`report` is the `DeskReport` of the desk and `pictures` those of its charts by id; reporting does not import the domain."""
    texts = {s.key: Section(s.title, tuple(line for text in s.text.splitlines() for line in _lines(text)) or (_NOT_WRITTEN,)) for s in report.sections}
    sections = _in_parts(report.code, texts, pictures) if report.code else texts.values()
    figures = Section("Figures", table=Table(("Figure", "Value"), tuple(_figures(report.figures)), (4.5, 1.5)))
    return ReportContent(report.title, *subtitle_and_day(report, today), (*sections, figures, *(_case(c) for c in report.case_studies), *_signed(report.code)), running_text=True)


def _in_parts(code, texts: dict[str, Section], pictures):
    if code.key_votes:
        texts["key_votes"] = replace(texts["key_votes"], sentences=tuple(s for s in texts["key_votes"].sentences if s != _NOT_WRITTEN), table=_key_votes(code.key_votes))
    for group in code.sections:
        yield Section(group.title)
        yield from (replace(texts[key], part=True) for key in group.parts)
        yield from (_chart(chart, pictures[chart.id]) for chart in code.charts if chart.section == group.key)


def _key_votes(votes) -> Table:
    rows = tuple((Quoted(", ".join(filter(None, (v.company, v.day and _day(v.day)))), SOURCE),
                  Quoted(f"{v.item}. Proposed by {_PROPONENTS.get(v.proponent, 'others')}", SOURCE),
                  Quoted(". ".join(filter(None, (v.vote.replace("_", " ").capitalize(), v.against_management and "Management recommended otherwise", v.reason))), SOURCE),
                  Label(_RESULTS.get(v.result, "Not recorded"))) for v in votes)
    return Table(("Company", "Item", "Our vote and reason", "Result"), rows, (1.3, 1.9, 2.0, 0.8))


def _chart(chart, drawn) -> Section:
    about = (said(Label(drawn.subtitle)),) if drawn.subtitle else ()
    if drawn.png and not chart.widget.table:
        data, (width, height) = drawn.image
        return Section(drawn.title, about, picture=Picture(data, round(min(_WIDEST, width / _PIXELS, _TALLEST * width / height), 2), drawn.title), part=True)
    rows = tuple(tuple(None if v in (None, "") else Label(_cell(v)) for v in row) for row in drawn.rows)
    return Section(drawn.title, about, Table(tuple(drawn.columns), rows), part=True)


def _cell(value: str | int | float) -> str:
    return value if isinstance(value, str) else f"{value:,}"


def _day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _signed(code):
    if code and (s := code.signature):
        yield Section("Approval", (said(Label(f"Approved by {s.body} on {_day(s.approved_on)} and signed by {s.name}, {s.role}.")),))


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
