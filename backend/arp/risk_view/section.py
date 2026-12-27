"""Find a company's risk section in plain text (theme-risk-mode A1): shared by the risk view and risk mode."""

from __future__ import annotations

import json
import re
from itertools import accumulate
from pathlib import Path

START = re.compile(r"^(Item\s+1A\b|(D\.\s*)?Risk Factors\.?$|Risk and opportunity report|Principal risks|Risk report\b|Risikobericht)", re.I)
_RUN_IN = re.compile(r"^RISK FACTORS\. \S")  # GE: the heading and the first sentence on one line
_ITEM = re.compile(r"^Item\s", re.I)
STOP = re.compile(r"^Item\s+(1B|1C|2|4)\b", re.I)
# Not a heading when the next line is a page number or range (a contents entry) or goes on with the sentence (a cross-reference:
# "Refer to Item 1A. Risk Factors for ..."). Only Item and stop lines check for a connecting word, since other start
# headings wrap that way ("Principal risks / and uncertainties").
_NOT_HEADING = re.compile(r"^\s*(\d[\d\s,–-]*$|[.,;:)”’])")
_CONTINUES = re.compile(r"^\s*(for|on|in|of|and|to|the|which|as|or)\b")
_LEADS_IN = re.compile(r"\b(the|in|and|or|see|to|our|under|of|with|this|heading|also)\s*$|,\s*$")  # "... see the / Item 1A. Risk Factors" (Pfizer)
_PAGE = re.compile(r"^[\d\s|–-]+$")
_POINTER_CHARS = 2000  # a shorter Item 1A section is a contents row or only names the place of the risk factors
STOPS = [s.lower() for s in json.loads((Path(__file__).parent / "data" / "section_stops.json").read_text())]


def clean(line: str) -> str:
    return line.strip().strip("#*").strip()


def is_start(line: str) -> bool:
    return bool(START.match(clean(line)) or _RUN_IN.match(clean(line)))


def _is_stop(line: str, titles: set[str]) -> bool:
    s = clean(line)
    if STOP.match(s) or s.lower().startswith(tuple(STOPS)):
        return True
    name, dot, _ = s.partition(". ")  # "LEGAL PROCEEDINGS. There are ..."
    return _title(s) in titles or bool(dot and name.isupper() and _title(name) in titles)


def _title(line: str) -> str:
    return clean(line).strip(" |.").lower()


def _titles_after_risk_factors(lines: list[str]) -> set[str]:
    """The entries that follow "Risk Factors" in the table of contents of a filing without "Item 1A" headings (Citigroup,
    Morgan Stanley, GE): the headings that end its risk section."""
    filled = [line for line in lines if line.strip()]
    for i, line in enumerate(filled[:-1]):
        if _title(line) == "risk factors" and re.match(r"(1A\b[\s|]*)?(\d+)?$", clean(filled[i + 1]), re.I):
            entries = [_title(e) for e in filled[i + 1 : i + 10] if not _PAGE.match(e)]
            return {e for e in entries if len(e) > 8 and "risk" not in e}
    return set()


def _longest(spans: list[tuple[int, int]]) -> tuple[int, int] | None:
    return max(spans, key=lambda s: s[1] - s[0], default=None)  # the first of equally long ones


def find_risk_section(text: str) -> tuple[int, int] | None:
    """Char offsets (end exclusive) of the risk section: the longest span from an "Item 1A" heading to the next item. A filing
    without one, or whose Item 1A only points elsewhere, gets the longest span from any start line to the next stop line. A
    span that runs to the end of the text counts only when no other is long enough."""
    lines = text.split("\n")
    offsets = list(accumulate((len(line) + 1 for line in lines), initial=0))

    def heading(i: int, strict: bool) -> bool:
        nxt = next((later for later in lines[i + 1:] if later.strip()), "")
        before = next((earlier for earlier in reversed(lines[:i]) if earlier.strip()), "")
        return not _NOT_HEADING.match(nxt) and not (strict and (_CONTINUES.match(nxt) or _LEADS_IN.search(before)))

    def spans(item: bool, titles: set[str]) -> list[tuple[int, int]]:
        starts = [i for i, line in enumerate(lines) if is_start(line) and bool(_ITEM.match(clean(line))) == item and heading(i, strict=item)]
        stops = [j for j, line in enumerate(lines)  # Item 1A ends at the next item, not at a wrapped line "forecast the ..." (Duke)
                 if (STOP.match(clean(line)) if item else _is_stop(line, titles)) and heading(j, strict=True)] if starts else []
        return [(offsets[i], next((offsets[j] for j in stops if j > i), len(text))) for i in starts]

    def best(found: list[tuple[int, int]]) -> tuple[int, int] | None:
        return _longest([s for s in found if s[1] < len(text) and s[1] - s[0] >= _POINTER_CHARS]) or _longest(found)

    item = best(spans(True, set()))
    if item and item[1] - item[0] >= _POINTER_CHARS:
        return item
    return _longest([s for s in (item, best(spans(False, _titles_after_risk_factors(lines)))) if s])
