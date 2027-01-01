"""The proxy research memo of a meeting as a file: the lines of the stored-value memo, sorted into sections."""

from __future__ import annotations

import re
from datetime import date

from arp.reporting.standard.company_stewardship import _lines
from arp.reporting.standard.content import ReportContent, Section

HEADING = re.compile(r"^\d+\. ")


def memo_content(company: str, text: str, today: date) -> ReportContent:
    """`text` is the memo as the screen shows it: a title, a line with the policy, then numbered headings with their points below them."""
    _title, subtitle, *lines = text.splitlines()
    sections: list[tuple[str, list[str]]] = []
    for line in filter(None, lines):
        if HEADING.match(line):
            sections.append((HEADING.sub("", line).capitalize(), []))
        else:
            sections[-1][1].append(line.removeprefix("• "))
    return ReportContent(f"{company}: proxy research memo", subtitle, today, tuple(Section(h, _lines("\n".join(points))) for h, points in sections), running_text=True)
