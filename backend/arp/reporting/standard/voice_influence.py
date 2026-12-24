"""The VOICE influence report of a client as a file (spec voice-influence, decision 19)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date

from arp.reporting.standard.content import Cell, Chart, Label, Num, Quoted, ReportContent, Section, Sentence, Series, Table, said
from arp.reporting.standard.engagement_report import MISSING, SOURCE, subtitle_and_day

BLUE = "#2B6CD9"
FIR = "Reporting carried out in accordance with the FIR – engagement assessment method VOICE."
CLASSES = ("Transformation", "Contributory", "Signal", "No influence")
NO_CLASS, NO_LEVEL, NO_TYPE = "No class", "No level", "No type"
TYPES = ("Transparency", "Operational", "Strategic", NO_TYPE)
BELOW_PROBABLE = (None, "1", "2")
CRITERIA = {"request": "Request", "follow_up": "Follow-up", "outcome": "Outcome", "clues": "Clues", "obstacle": "Obstacle", "recognised": "Recognised"}
ROLES = {"bilateral": "Bilateral", "lead": "Lead", "active": "Active support", "passive": "Passive support"}
RESULTS = {"reached": "Reached", "partly": "Partly reached", "not_reached": "Not reached"}
FIR_FIELDS = ("Issuer", "Goal", "Goal type", "Role", "Started", "Status", "Closed", "Result", "Contacts", "Escalation", "Receptiveness",
              "Level", "Class", "Evidence")
METHOD = (
    ("1 No influence", "Goal and reason on record, one contact that asks for an answer"),
    ("2 Not demonstrable", "At least one more contact on a later day"),
    ("3 Probable", "A company document proves the change, in time after our contacts"),
    ("4A Very likely", "Level 3, our added value, and 3 of 5 clues"),
    ("4B Very likely", "Level 3, our added value, and an obstacle removed after joint work"),
    ("5 Recognised", "Level 3, our added value, and a company document that names us and the goal"))


def voice_influence(report, today: date, fmt: str) -> ReportContent:
    """`report` is the `DeskReport` of the desk; reporting does not import the domain. Only PowerPoint shows the chart."""
    voice, year = report.voice, report.year
    by_class = Counter(_class_row(g) for g in voice.goals)
    sections = [_summary(voice, year), _classes(voice.goals, year)]
    if fmt == "pptx":
        bars = (NO_CLASS, *reversed(CLASSES))  # PowerPoint draws the first bar at the bottom
        sections.append(Section("Goals by class", chart=Chart("bar", "Class", bars, (Series("Goals", tuple(_count(by_class[c]) for c in bars)),), BLUE)))
    sections += [
        _listed(f"Goals closed in {year}", ("Company", "Goal", "Goal type", "Role", "Level", "Class"), (
            (_stored(g.company), _stored(g.goal), _label(g.goal_type), Label(ROLES[g.role]), *_level_and_class(g)) for g in voice.goals),
            (1.2, 1.7, 0.9, 0.7, 0.8, 0.9), said("No goal was closed in the year.")),
        _listed("Criteria met", ("Company", *CRITERIA.values()), (
            (_stored(g.company), *(Label("Yes" if getattr(g.criteria, c) == "yes" else "No") for c in CRITERIA)) for g in voice.goals),
            (1.5, 0.7, 0.8, 0.75, 0.6, 0.75, 0.9), said("No goal was closed in the year.")),
        _listed("Sources", ("Company", "Shows", "Source"), (
            (_stored(g.company), Label(s.shows), _stored(s.source)) for g in voice.goals for s in g.sources),
            (1.5, 1.3, 3.2), said("No closed goal has a proven change.")),
        _method(fmt),
        _listed("FIR reporting fields", FIR_FIELDS, map(_fir_row, (*voice.goals, *voice.open_goals)), (), said("No goals."), excel_only=True),
    ]
    return ReportContent(report.title, *subtitle_and_day(report, today), tuple(sections), running_text=fmt != "pptx")


def _summary(voice, year: int) -> Section:
    closed, still_open = len(voice.goals), len(voice.open_goals)
    proven = sum(g.level not in BELOW_PROBABLE for g in voice.goals)
    lines = [
        said(_count(closed), _were(closed, " goal was", " goals were"), " closed in ", Label(str(year)), ". ", _count(proven), " of them reached level ",
             Label("3"), " or higher."),
        said(_count(still_open), _were(still_open, " goal is", " goals are"), " still open. A goal gets its level in this report once it is closed.")]
    if voice.unnamed:
        lines.append(said(_count(voice.unnamed), _were(voice.unnamed, " company is shown without its name for at least one goal, because that goal has", " companies are shown without their names for at least one goal, because these goals have"),
                          " not been cleared for naming."))
    return Section("Summary", (*lines, said(FIR)))


def _classes(goals: list, year: int) -> Section:
    n = Counter((_class_row(g), g.goal_type or NO_TYPE) for g in goals)
    rows = []
    for name in (*CLASSES, NO_CLASS):
        parts = tuple(_count(n[name, t]) for t in TYPES)
        rows.append((Label(name), *parts, _sum(parts)))
    totals = tuple(_sum(tuple(row[i] for row in rows)) for i in range(1, len(TYPES) + 2))
    return Section(f"Classes in {year}", table=Table(("Class", *TYPES, "Total"), (*rows, (Label("All"), *totals)), (1.5, 1, 1, 0.9, 0.8, 0.8)))


def _method(fmt: str) -> Section:
    cut = (said("A text that ends with … is longer. The PDF and the Excel file have all of it."),) if fmt == "pptx" else ()
    return Section("Method", (
        said("Each closed goal gets the highest level whose tests are all met. Every test is a yes or no from a dated record, so a level is a minimum."),
        said(Label("Our settings where FIR gives no number: level 4A needs 3 of 5 clues, one of them from the company. A change counts from 30 days after "
                   "the first contact to 24 months after the last contact before it.")),
        *cut,
    ), Table(("Level", "Met when"), tuple((Label(level), Label(when)) for level, when in METHOD), (1.5, 4.5)))


def _listed(heading: str, columns: tuple[str, ...], rows: Iterable[tuple[Cell, ...]], widths: tuple[float, ...], when_empty: Sentence, excel_only: bool = False) -> Section:
    if found := tuple(rows):
        return Section(heading, table=Table(columns, found, widths), excel_only=excel_only)
    return Section(heading, (when_empty,), excel_only=excel_only)


def _fir_row(g) -> tuple[Cell, ...]:
    is_closed = hasattr(g, "closed_on")
    ending = (Label("Closed"), _day(g.closed_on), Label(RESULTS[g.result])) if is_closed else (Label("Ongoing"), None, None)
    evidence = _stored("; ".join(f"{s.shows}: {s.source}" for s in g.sources)) if is_closed and g.sources else None
    return (
        _stored(g.company), _stored(g.goal), _label(g.goal_type), Label(ROLES[g.role]), _day(g.started_on, " (engagement)" if g.started_with_engagement else ""), *ending, _count(g.contacts),
        Label("Yes" if g.escalated else "No"), MISSING, *(_level_and_class(g) if is_closed else (None, None)), evidence)


def _level_and_class(g) -> tuple[Label, Label]:
    return Label(g.level_name or NO_LEVEL), Label(g.voice_class or NO_CLASS)


def _class_row(g) -> str:
    return g.voice_class if g.voice_class in CLASSES else NO_CLASS


def _count(n: int) -> Num:
    return Num(n, "int", SOURCE)


def _sum(parts: tuple[Num, ...]) -> Num:
    return Num(sum(p.value for p in parts), "int", SOURCE, parts=parts)


def _were(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def _stored(text: str) -> Quoted:
    return Quoted(text, SOURCE)


def _label(text: str | None) -> Cell:
    return Label(text) if text else None


def _day(iso: str | None, of: str = "") -> Cell:
    if not iso:
        return None
    on = date.fromisoformat(iso)
    return Label(f"{on.day} {on:%b %Y}{of}")
