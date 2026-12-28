"""Cuts the risk section of an annual report into statements: a heading that names one risk, and the text below it."""

from __future__ import annotations

import re
from typing import NamedTuple

_BULLET = "•●▪"
_PAGE = re.compile(r"-?[A-Z]?[\d\sivx|–-]+$|table of contents$", re.IGNORECASE)
_SPEAKS_OF_RISK = re.compile(
    r"\b(may|could|might|can|would|will|adverse\w*|harm\w*|subject to|depend\w*|risks?|expos\w*|unable|fail\w*|significant\w*|"
    r"affect\w*|impact\w*|disrupt\w*|uncertain\w*)\b", re.IGNORECASE)
_NO_HEADING = re.compile(
    r"^(risks? (related|relating|associated)|item |table of contents|general risk|see |for (more|additional|further)|refer |in addition|"
    r"as (discussed|described)|the following|you should|these (risks|and)|note )", re.IGNORECASE)
# How a paragraph goes on that belongs to the statement before it.
_GOES_ON = re.compile(
    r"^(additional(ly)?|further(more)?|moreover|for example|for instance|if|as a (result|consequence)|also|similarly|however|although|while|when|"
    r"to the extent|there (can|is|are)|such|this|these|those|it |they|certain of|accordingly|consequently|because|in (the|some|many|certain|recent|"
    r"\d|\w+ (20)?\d\d)|on (\w+ )?\d|during|under|with respect|any of|other |finally|we (have|also)|our (failure|inability) to do)\b", re.IGNORECASE)
_SHORTEST, _LONGEST = 45, 420
_SCARCE = 5000  # characters per heading; above it the headings have no line of their own (RTX, FedEx, Union Pacific)
_RUN_IN = re.compile(rf"(?P<heading>.{{{_SHORTEST - 1},{_LONGEST}}}?)(?:\.\s+(?=[A-Z“\"])|\s[–—]\s)")  # "Heading. Text" or "Heading – Text"


class Statement(NamedTuple):
    heading: str
    body: str


def statements(section: str) -> list[Statement]:
    lines = _lines(section)
    own_line = _cut(lines, {i: lines[i] for i in range(len(lines)) if _is_heading(lines, i)})
    if len(own_line) * _SCARCE >= len(section):
        return own_line
    run_in = _cut(lines, {i: heading for i, line in enumerate(lines) if (heading := _run_in_heading(line))})
    return max(own_line, run_in, key=len)


def _lines(section: str) -> list[str]:
    lines = [re.sub(r"\s+", " ", line).strip(" ▪*#|") for line in section.split("\n")]
    return [line for line in lines if line.strip(_BULLET + " ") and not _PAGE.fullmatch(line)]


def _is_heading(lines: list[str], i: int) -> bool:
    """One or two sentences on a line of their own that speak of what may happen, with a longer paragraph below."""
    line, below = lines[i].strip(_BULLET + " "), lines[i + 1:i + 3]
    return bool(below) and _names_a_risk(line) and line.count(". ") <= 1 and not line.endswith((":", ";", ",")) \
        and len(" ".join(below)) > 1.3 * len(line) and len(below[0]) > 0.8 * len(line)


def _names_a_risk(text: str) -> bool:
    return _SHORTEST <= len(text) <= _LONGEST and text[0].isupper() and bool(_SPEAKS_OF_RISK.search(text)) and not _NO_HEADING.match(text)


def _run_in_heading(line: str) -> str | None:
    """The first sentence of a paragraph, when the paragraph opens a new risk and goes on for longer than the sentence."""
    found = None if line[0] in _BULLET or _GOES_ON.match(line) else _RUN_IN.match(line)
    if not found or not _names_a_risk(found["heading"]) or len(line) - found.end() < max(200, len(found["heading"])):
        return None
    return found["heading"]


def _cut(lines: list[str], headings: dict[int, str]) -> list[Statement]:
    at = sorted(headings)
    out = []
    for i, end in zip(at, [*at, len(lines)][1:], strict=True):
        rest = lines[i][len(headings[i]):].strip(" .–—")  # the paragraph itself, when the heading is its first sentence
        out.append(Statement(headings[i].strip(_BULLET + " "), " ".join(filter(None, [rest, *lines[i + 1:end]]))))
    return out
