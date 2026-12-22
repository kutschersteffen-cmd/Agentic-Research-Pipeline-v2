"""Finding the questions of an incoming RFP (spec §2): the model reports them, the code keeps only those it can locate."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from pydantic import BaseModel, Field

from arp.platform.llm.base import LLMClient
from arp.rfp.draft import Entry
from arp.rfp.locations import Layout, paragraph_index
from arp.rfp.match import Match, Matcher
from arp.rfp.text import is_placeholder, normalise

_SYSTEM = """You find the questions an investor asks in an RFP file, and where each answer goes.
The file is given as one line per location: `[location] text`. Locations are `<sheet>!<cell>` in Excel,
`P<n>` (a paragraph) and `T<t>R<r>C<c>` (a table cell) in Word. Excel cells that are empty are not listed.
You may get only part of a file: report questions only from "Lines to check". The lines of "Context before" and
"Context after" are for orientation: never report a question located in them, but an answer location may lie in them.

For every question, return:
- location: the location of the question text, exactly as listed;
- question: the text at that location, copied exactly;
- answer_location: where the answer is to be written.
  - A question in a cell: the empty or placeholder cell (such as `[Response]`) where the investor expects the answer,
    usually next to or below it. In Excel it may be an empty cell that is not listed.
  - A question in a Word paragraph: always the question's own `P<n>`, meaning "after this paragraph", even when an
    empty or placeholder paragraph follows it (that paragraph then receives the answer).

Instructions, headings, section titles and contact details are not questions."""


class ReportedQuestion(BaseModel):
    location: str
    question: str
    answer_location: str


class DetectedQuestions(BaseModel):
    questions: list[ReportedQuestion] = Field(default_factory=list)


class Detected(BaseModel):
    location: str
    answer_location: str
    question: str


def _located(layout: Layout, q: ReportedQuestion) -> bool:
    text, answer = layout.text(q.location), layout.text(q.answer_location)
    if text is None or not normalise(q.question) or normalise(text) != normalise(q.question) or answer is None:
        return False
    if paragraph_index(q.answer_location) is not None:
        return q.answer_location == q.location  # "after this paragraph": only the question's own P<n>
    return q.answer_location != q.location and is_placeholder(answer)


def prompt_lines(layout: Layout) -> str:
    return "\n".join(f"[{loc}] {text}" if text.strip() else f"[{loc}] (empty)" for loc, text in layout.items)


@dataclass(frozen=True)
class Known:
    """A question the code found by matching: its answer place is certain, and the library has a match for it."""

    location: str
    answer_location: str
    question: str
    match: Match


def known_questions(layout: Layout, entries: list[Entry]) -> list[Known]:
    """Every location whose text matches an active entry and whose answer place is certain, in file order. A place
    another question already has is not certain."""
    matcher, taken, found = Matcher(entries), set(), []
    for location, text in layout.items:
        match = matcher.match(text) if text.strip() else None
        place = layout.certain_answer_place(location) if match else None
        if place is not None and place not in taken:
            taken.add(place)
            found.append(Known(location, place, text, match))
    return found


BATCH_LINES, CONTEXT_LINES = 150, 10
Range = tuple[str, str]  # the first and last location of lines the model has not read


@dataclass
class Found:
    questions: list[Detected]  # in file order
    not_located: int  # reported questions that could not be located
    not_read: list[Range]  # the batches that failed twice, neighbours joined


def _spans(layout: Layout, ranges: list[Range] | None) -> list[tuple[int, int]]:
    """The batches as index spans of `layout.items`: the whole file, or the given ranges, in batches of BATCH_LINES."""
    whole = [(0, len(layout.items))] if ranges is None else [(layout.order[a], layout.order[b] + 1) for a, b in ranges]
    return [(start, min(start + BATCH_LINES, end)) for first, end in whole for start in range(first, end, BATCH_LINES)]


def _batch_prompt(layout: Layout, start: int, end: int, taken: set[str]) -> str:
    def lines(a: int, b: int) -> str:
        return "\n".join(f"[{loc}] {text}" if text.strip() else f"[{loc}] (empty)"
                          for loc, text in layout.items[a:b] if loc not in taken)

    before, after = lines(max(0, start - CONTEXT_LINES), start), lines(end, end + CONTEXT_LINES)
    return "\n\n".join(part for part in (
        f"Context before (neighbouring lines, not to be checked):\n{before}" if before else "",
        f"Lines to check:\n{lines(start, end)}",
        f"Context after (neighbouring lines, not to be checked):\n{after}" if after else "",
    ) if part)


async def _read_batch(layout: Layout, llm: LLMClient, start: int, end: int, taken: set[str], limit: asyncio.Semaphore) -> list[ReportedQuestion] | Exception:
    """What the model reports for the lines [start, end), or the error when it failed twice. A question must lie in these lines;
    its answer place may lie in the context."""
    own = {loc for loc, _ in layout.items[start:end]} - taken
    if not own:
        return []
    error: Exception = RuntimeError("no attempt")
    for _ in range(2):
        try:
            async with limit:
                out, _ = await llm.complete_structured(system=_SYSTEM, prompt=_batch_prompt(layout, start, end, taken),
                                                       output_model=DetectedQuestions, max_tokens=16384)
            # a location the file does not list is kept: it counts as not located; one of another batch is that batch's
            return [q for q in out.questions if q.location in own or q.location not in layout.order]
        except Exception as exc:  # noqa: BLE001 - tried once more, then reported as not read
            error = exc
    return error


async def find_questions(layout: Layout, llm: LLMClient, taken: set[str] = frozenset(), *, ranges: list[Range] | None = None,
                         limit: asyncio.Semaphore | None = None) -> Found:
    """The model reads the file (or `ranges` of it) in batches in parallel. `taken`: locations that already are a question
    or an answer place; none of them is sent to the model or accepted from it. All batches failing raises."""
    limit = limit or asyncio.Semaphore(8)
    spans = _spans(layout, ranges)
    reports = await asyncio.gather(*(_read_batch(layout, llm, a, b, set(taken), limit) for a, b in spans))
    failures = [r for r in reports if isinstance(r, Exception)]
    if spans and len(failures) == len(spans):
        raise failures[0]
    candidates = sorted((q for r in reports if not isinstance(r, Exception) for q in r), key=lambda q: layout.order.get(q.location, 0))
    kept: dict[str, Detected] = {}
    not_located = 0
    for q in candidates:
        if q.location in kept or q.location in taken or q.answer_location in taken:
            continue
        # a second question for an answer location already taken would overwrite the first answer on export: the first in the file keeps it
        if _located(layout, q) and all(d.answer_location != q.answer_location for d in kept.values()):
            kept[q.location] = Detected(location=q.location, answer_location=q.answer_location, question=layout.text(q.location))
        else:
            not_located += 1
    not_read: list[tuple[int, int]] = []
    for (a, b), report in zip(spans, reports, strict=True):
        if isinstance(report, Exception):
            not_read = [*not_read[:-1], (not_read[-1][0], b)] if not_read and not_read[-1][1] == a else [*not_read, (a, b)]
    return Found(sorted(kept.values(), key=lambda d: layout.order[d.location]), not_located,
                 [(layout.items[a][0], layout.items[b - 1][0]) for a, b in not_read])


async def detect_questions(layout: Layout, llm: LLMClient, taken: set[str] = frozenset()) -> tuple[list[Detected], int]:
    """(the located questions in file order, how many reported questions could not be located), for the whole file."""
    found = await find_questions(layout, llm, taken)
    return found.questions, found.not_located
