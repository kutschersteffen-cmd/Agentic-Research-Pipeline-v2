"""Grounding of what stands around a cited number: its row, the year of its column, its unit, whether it is the whole or a part
(as the field asks), and whether it is an actual figure or a target. Read from the place of the number on
the PDF page; what the page does not show beside the number is no doubt, only what speaks against the answer is."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from arp.extraction.number_checks import AHEAD, PART, WHOLE, Wanted, dimensions_of, prints, wanted
from arp.extraction.printed_numbers import PrintedNumber, read_printed_numbers
from arp.schemas.common import Citation, SourceDocument
from arp.schemas.datapoints import FieldDefinition

HEADING = 30  # characters of the column, the nearest line first: what stands further up may be running text
SENTENCE = 14  # words: a longer row is running text, not a row of a table
_GOES_ON = re.compile(r"(?:thousand|million|billion|crore|lakh)s?\b|(?:per|in|for|of|and|as|at|by|from|to|was|were|with|compared)\b", re.IGNORECASE)
_WORD = re.compile(r"[^\W\d_]{2,}")


def surrounding_doubts(field: FieldDefinition, value: float, years: frozenset[int], citations: Iterable[Citation],
                       documents_by_id: dict[str, SourceDocument]) -> list[str]:
    """What the surroundings of the cited number say against the answer. `years`: the names its reporting year can carry, empty when
    unknown. One cited place without a doubt is enough; a number not found on its page (a picture, another format) raises none."""
    want = wanted(field)
    if want is None:
        return []
    doubts = [list(_against(n, want, _printed_as(n, years, row), c.quote))
              for c in citations for n, row in _cited(c, value, documents_by_id.get(c.doc_id))]
    return min(doubts, key=len, default=[])


def _cited(citation: Citation, value: float, doc: SourceDocument | None) -> list[tuple[PrintedNumber, list[PrintedNumber]]]:
    """The places on the cited page that print the number, those whose row shares most words with the quote; each with its row."""
    if doc is None or citation.page is None or not (doc.local_path or "").lower().endswith(".pdf") or not Path(doc.local_path).is_file():
        return []
    page = [n for n in read_printed_numbers(doc.local_path) if n.page == citation.page]
    here = [n for n in page if prints(n.text, abs(value))]
    quoted = set(_WORD.findall(citation.quote.lower()))
    shared = [len(quoted & set(_WORD.findall(f"{n.left} {n.right}".lower()))) for n in here]
    return [(n, [m for m in page if (m.above, m.below) == (n.above, n.below)]) for n, s in zip(here, shared, strict=True) if s == max(shared)]


def _printed_as(n: PrintedNumber, years: frozenset[int], row: list[PrintedNumber]) -> frozenset[int]:
    """A year to March 2026 is called 2025 or 2026; a row that has a column for each means the later one."""
    here = {m.year for m in row if m.year in years}
    return frozenset({max(here)}) if here else years


def _in_sentence(n: PrintedNumber) -> bool:
    return bool(_GOES_ON.match(n.right)) or len(_WORD.findall(f"{n.left} {n.right}")) > SENTENCE


def _against(n: PrintedNumber, want: Wanted, years: frozenset[int], quote: str) -> Iterable[str]:
    in_sentence = _in_sentence(n)  # then what stands above it is no column
    beside = want.label.sub(" ", n.near[-90:] if in_sentence else f"{n.near[-90:]} {n.column[:HEADING]}")
    if not want.label.search(f"{n.around} {quote}"):
        yield f"Neither the row nor the headings of {n.text} name what is asked for; its row reads \"{n.left[-80:].strip()}\"."
    if years and n.year and not in_sentence and n.year not in years:
        yield f"{n.text} stands in the column of {n.year}."
    if not want.percent and not want.rate and n.percent:
        yield f"{n.text} is a percentage."
    unit = " ".join(n.right.split()[:2])
    same = want.dimensions | ({"mass"} if "emissions" in want.dimensions else set())  # "tonnes" in a table of emissions
    if want.dimensions and (printed := dimensions_of(f"{n.text} {unit}")) and not printed & same:
        yield f"{n.text} is printed with another unit: {unit}."
    if want.whole and PART.search(beside) and not WHOLE.search(beside):
        yield f"{n.text} may be a part and not the whole: \"{beside.strip()}\"."
    if want.part and WHOLE.search(beside) and not want.part.search(f"{n.around} {quote}"):
        yield f"{n.text} may be the whole and not the part: \"{beside.strip()}\"."
    if not want.ahead and AHEAD.search(beside):
        yield f"{n.text} may be a target or a base year and not the figure of the year: \"{beside.strip()}\"."
