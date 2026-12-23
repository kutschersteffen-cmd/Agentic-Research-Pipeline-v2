"""`Prepare` of an engagement as a file (spec engagement-desk, slice 2): what the record says before the next talk."""

from __future__ import annotations

from datetime import date

from arp.reporting.standard.company_stewardship import _day, _lines, _with_due
from arp.reporting.standard.content import ReportContent, Section, said

INTERNAL = "Internal"


def brief_content(e, today: date) -> ReportContent:
    """`e` is the `EngagementPage` of the desk; reporting does not import the domain."""
    last = next((h for h in e.events if h.contact_id), None)
    goal = (*_lines(e.goal or e.question or "No goal yet"), *(_goal_details(e)))
    sections = [
        Section("What we want", goal),
        Section("Where we stand", (
            *_lines(e.step, "Step"),
            *(_lines(f"{last.title}, {_day(last.at)}" if last.at else last.title, "Last contact") if last else (said("No contact yet."),)),
            *_lines(last and last.text), *_lines(e.next_step and _with_due(e.next_step.text, e.next_step.due), "Next step"))),
        *_not_met(e.not_met),
        Section("Open promises", _several([_with_due(p.text, p.due) for p in e.promises if p.status == "open"])),
        Section("Questions", _several([q.question for q in e.open_questions])),
    ]
    subtitle = f"{INTERNAL}. {e.theme}." + (" Some entries are example data." if e.simulated else "")
    return ReportContent(e.company, subtitle, today, tuple(sections), running_text=True)


def _not_met(found: list) -> tuple[Section, ...]:
    if not found:
        return ()
    return (Section("What the company does not meet yet", tuple(
        line for n in found for line in (*_lines(n.text), *_lines(value_text(n.value, n.unit), "Found"), *_lines(n.source, "Source")))),)


def value_text(value: bool | float | str, unit: str | None) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    shown = f"{value:,.10g}" if isinstance(value, float | int) else value
    return f"{shown} {unit}" if unit else shown


def _goal_details(e):
    if not e.objective:
        return ()
    return (*_lines(e.objective.measured_by, "Measured by"), *_lines(e.objective.target_date and _day(e.objective.target_date), "Until"))


def _several(texts: list[str]):
    return tuple(line for text in texts for line in _lines(text)) or (said("None."),)
