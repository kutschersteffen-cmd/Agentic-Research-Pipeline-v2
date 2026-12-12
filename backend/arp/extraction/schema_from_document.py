"""Draft an extraction schema from a whole standard (spec schema-from-document): cut the document into windows, ask
the model for one field per requirement in each window, keep a field only when its quote is really in the window,
merge repeats and cap the count. Pure functions here; the stored draft and its run are in `schema_drafts.py`."""

from __future__ import annotations

import asyncio
import bisect
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from pydantic import BaseModel, Field

from arp.extraction.schema_builder import _readable_unit
from arp.platform.llm.base import LLMClient
from arp.schemas.authority_taxonomy import merge_key
from arp.schemas.datapoints import FieldDataType, FieldDefinition, SourceRef

WINDOW_TOKENS = 6_000  # estimated tokens (len // 4) a window holds at most
_LIMIT_CHARS = WINDOW_TOKENS * 4
MAX_PARALLEL = 4
MAX_QUOTE = 300
MAX_SOURCES = 5
MAX_FIELDS = 300

KINDS = {
    "criteria": "Propose one field per technical screening criterion or threshold a company report can show it meets.",
    "disclosures": "Propose one field per disclosure requirement a company report can answer.",
}

SYSTEM_PROMPT = """\
You turn a standard (law, taxonomy or reporting framework) into the fields of an extraction schema, \
so that each requirement can later be read out of a company's report.

For each field:
- name: short and specific, as the standard names the requirement.
- description: exactly what the requirement asks for, in plain language.
- extraction_instructions: precise enough that two analysts reading the same report would extract the same \
  value; say what counts, what to do when it is not disclosed (report as not found, never estimate).
- data_type: boolean for a requirement a company meets or not, number or percentage for a threshold, string for \
  a text disclosure, enum only with allowed_values. unit: a plain unit code such as "%" or "tCO2e", or null.
- seed_keywords: 3-8 words a report would use near this requirement.
- quote: a sentence or phrase copied word for word from the text you are given (at most 300 characters) that \
  states the requirement. Never write a quote from memory.
Skip definitions, recitals and anything a company report cannot answer. Propose nothing when the text has no \
requirement. Do not repeat a requirement you have already proposed."""


class ProposedField(BaseModel):
    name: str
    description: str
    data_type: FieldDataType
    unit: str | None = None
    allowed_values: list[str] | None = None
    extraction_instructions: str
    seed_keywords: list[str] = Field(default_factory=list)
    quote: str


class WindowFields(BaseModel):
    fields: list[ProposedField] = Field(default_factory=list)


@dataclass(frozen=True)
class Window:
    start: int  # offset of `text` in the whole document text, to find the page of a quote
    text: str

    @cached_property
    def squashed(self) -> tuple[str, list[int]]:
        """`_squash(text)`, worked out once however many fields are checked against the window."""
        return _squash(self.text)


def _paragraphs(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """(start, end) of the non-empty paragraphs of text[start:end], split at blank lines."""
    out, pos = [], start
    for part in text[start:end].split("\n\n"):
        if part.strip():
            out.append((pos, pos + len(part)))
        pos += len(part) + 2
    return out


def _pieces(start: int, end: int) -> list[tuple[int, int]]:
    """A span over the limit cut at the limit; a span within it as it is."""
    return [(s, min(s + _LIMIT_CHARS, end)) for s in range(start, end, _LIMIT_CHARS)]


def _units(text: str, page_offsets: list[int], kind_of_file: str) -> list[tuple[int, int]]:
    """The pieces windows are made of: PDF pages, or paragraphs; a page over the limit is cut at paragraph breaks and a
    paragraph over the limit at the limit."""
    if kind_of_file != "pdf" or not page_offsets:
        return [piece for p in _paragraphs(text, 0, len(text)) for piece in _pieces(*p)]
    units = []
    for i, start in enumerate(page_offsets):
        stop = page_offsets[i + 1] if i + 1 < len(page_offsets) else len(text)
        end = start + len(text[start:stop].rstrip("\n"))
        if end == start:
            continue
        if (end - start) // 4 <= WINDOW_TOKENS:
            units.append((start, end))
        else:
            units.extend(piece for p in _paragraphs(text, start, end) for piece in _pieces(*p))
    return units


def windows(text: str, page_offsets: list[int], kind_of_file: str) -> list[Window]:
    """Windows of at most 6,000 estimated tokens in document order. Consecutive windows share one unit (a page or a
    paragraph), left out when it would push the next window over the limit."""
    units = _units(text, page_offsets, kind_of_file)
    size = lambda u: (u[1] - u[0]) // 4  # noqa: E731
    out: list[Window] = []
    i = 0
    while i < len(units):
        j, total = i, 0
        while j < len(units) and (j == i or total + size(units[j]) <= WINDOW_TOKENS):
            total += size(units[j])
            j += 1
        out.append(Window(units[i][0], text[units[i][0] : units[j - 1][1]]))
        if j >= len(units):
            break
        shared = j - 1 > i and size(units[j - 1]) + size(units[j]) <= WINDOW_TOKENS
        i = j - 1 if shared else j
    return out


def prompt(kind: str, focus: str | None, window: Window) -> str:
    focus_line = f"Only cover: {focus}\n" if focus else ""
    return f"{KINDS[kind]}\n{focus_line}\nText:\n{window.text}"


def _squash(text: str) -> tuple[str, list[int]]:
    """The text with every whitespace run one space and letters case folded, and for each character its offset in
    the original."""
    out, where = [], []
    for i, ch in enumerate(text):
        if ch.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                where.append(i)
        else:
            for c in ch.casefold():
                out.append(c)
                where.append(i)
    return "".join(out), where


def verify(field: ProposedField, window: Window, page_offsets: list[int]) -> dict | None:
    """`{page, quote}` when the field's quote (at most 300 characters) is in the window, comparing without regard to
    whitespace and case; the page is the PDF page the quote starts on (None without page offsets). Else None."""
    quote = field.quote
    if len(quote) > MAX_QUOTE:
        return None
    squashed, where = window.squashed
    needle = _squash(quote)[0].strip()
    at = squashed.find(needle) if needle else -1
    if at < 0:
        return None
    page = bisect.bisect_right(page_offsets, window.start + where[at]) if page_offsets else None
    return {"page": page, "quote": quote}


def merge(fields: list[FieldDefinition]) -> tuple[list[FieldDefinition], int]:
    """One field per `merge_key(name)`: the first keeps its attributes, the others add their sources (at most 5).
    Returns the fields and how many were folded into an earlier one."""
    by_key: dict[str, FieldDefinition] = {}
    for f in fields:
        first = by_key.setdefault(merge_key(f.name), f)
        if first is not f:
            first.source_refs = [*first.source_refs, *f.source_refs][:MAX_SOURCES]
    return list(by_key.values()), len(fields) - len(by_key)


def cap(fields: list[FieldDefinition], limit: int = MAX_FIELDS) -> tuple[list[FieldDefinition], int]:
    """The first `limit` fields and how many were cut."""
    return fields[:limit], max(0, len(fields) - limit)


async def draft_fields(
    text: str, page_offsets: list[int], kind_of_file: str, *, kind: str, focus: str | None, document_id: str, title: str,
    llm: LLMClient, on_windows: Callable[[int], None] = lambda n: None, on_window_done: Callable[[int], None] = lambda n: None,
) -> tuple[list[FieldDefinition], dict]:
    """The merged, capped fields of a document and the report counts. `on_windows(n)` is called once the windows are
    cut, `on_window_done(k)` after k windows have answered. A failing model call ends the draft with its error."""
    cut = windows(text, page_offsets, kind_of_file)
    on_windows(len(cut))
    gate, done = asyncio.Semaphore(MAX_PARALLEL), 0

    async def ask(w: Window) -> list[ProposedField]:
        nonlocal done
        async with gate:
            answer, _usage = await llm.complete_structured(system=SYSTEM_PROMPT, prompt=prompt(kind, focus, w), output_model=WindowFields)
        done += 1
        on_window_done(done)
        return answer.fields

    tasks = [asyncio.ensure_future(ask(w)) for w in cut]
    try:
        proposed = await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            t.cancel()
        raise
    kept: list[FieldDefinition] = []
    dropped = 0
    for w, fields in zip(cut, proposed, strict=True):
        for p in fields:
            source = verify(p, w, page_offsets)
            if source is None:
                dropped += 1
                continue
            kept.append(FieldDefinition(
                name=p.name, description=p.description, data_type=p.data_type, unit=_readable_unit(p.unit),
                allowed_values=p.allowed_values, extraction_instructions=p.extraction_instructions, seed_keywords=p.seed_keywords,
                source_refs=[SourceRef(document_id=document_id, title=title, **source)],
            ))
    merged_fields, merged = merge(kept)
    final, cut_count = cap(merged_fields)
    report = {"windows": len(cut), "proposed": sum(len(f) for f in proposed), "dropped_unverified": dropped,
              "merged": merged, "cut": cut_count, "truncated": cut_count > 0, "fields": len(final)}
    return final, report
