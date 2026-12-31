"""Grounding of what stands around a cited number: its row, the year of its column, its unit, whether it is the whole or a part
(as the field asks), and whether it is an actual figure or a target. Read from the place of the number on
the PDF page; what the page does not show beside the number is no doubt, only what speaks against the answer is."""

from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import groupby
from pathlib import Path

from arp.extraction.number_checks import AHEAD, PART, WHOLE, Wanted, dimensions_of, prints, same_value, wanted
from arp.extraction.printed_numbers import PrintedNumber, read_printed_numbers
from arp.schemas.common import Citation, SourceDocument
from arp.schemas.datapoints import FieldDefinition

UNNAMED = "Neither the row nor the headings of"  # starts the doubt that speaks least: a report has its own words
MOST_ROWS = 15  # of a table that are added up
SMALLEST_TOTAL = 100  # below it, small numbers add up by chance
HEADING = 30  # characters of the column, the nearest line first: what stands further up may be running text
SENTENCE = 14  # words: a longer row is running text, not a row of a table
_GOES_ON = re.compile(r"(?:thousand|million|billion|crore|lakh)s?\b|(?:per|in|for|of|and|as|at|by|from|to|was|were|with|compared)\b", re.IGNORECASE)
_SAVED = re.compile(r"\bavoid\w*|\bsaved?\b|\bsavings?\b", re.IGNORECASE)
_WORD = re.compile(r"[^\W\d_]{2,}")


def surrounding_doubts(field: FieldDefinition, value: float, years: frozenset[int], citations: Iterable[Citation],
                       documents_by_id: dict[str, SourceDocument], row: str | None = None) -> list[str]:
    """What the surroundings of the cited number say against the answer. `years`: the names its reporting year can carry, empty when
    unknown. `row`: the label the model gave for the row of the number. One cited place without a doubt is enough; a number not found
    on its page (a picture, another format) raises none."""
    want = wanted(field)
    if want is None:
        return []
    doubts = [(list(_against(n, want, _printed_as(n, years, beside), c.quote)), n, page)
              for c in citations for n, beside, page in _cited(c, value, documents_by_id.get(c.doc_id), row)]
    fewest, n, page = min(doubts, key=lambda d: len(d[0]), default=([], None, []))
    if fewest and (total := total_of(n, page)):
        fewest.append(f"{n.text} is one of the rows that add up to {total.text}; the row of that total reads \"{_row_label(total)}\".")
    return fewest


def _cited(citation: Citation, value: float, doc: SourceDocument | None,
           row: str | None) -> list[tuple[PrintedNumber, list[PrintedNumber], list[PrintedNumber]]]:
    """The places on the cited page that print the number, those whose row shares most words with the quote and the named row; each with
    its row and all numbers of its page."""
    if doc is None or citation.page is None or not (doc.local_path or "").lower().endswith(".pdf") or not Path(doc.local_path).is_file():
        return []
    page = [n for n in read_printed_numbers(doc.local_path) if n.page == citation.page]
    here = [n for n in page if prints(n.text, abs(value))]
    here = [n for n in here if same_value(n.value, abs(value))] or here  # 1.3 and not the 13 of a note, which has the same digits
    quoted = set(_WORD.findall(f"{citation.quote} {row or ''}".lower()))
    shared = [len(quoted & set(_WORD.findall(f"{n.left} {n.right}".lower()))) for n in here]
    return [(n, [m for m in page if (m.above, m.below) == (n.above, n.below)], page) for n, s in zip(here, shared, strict=True) if s == max(shared)]


def total_of(n: PrintedNumber, page: list[PrintedNumber]) -> PrintedNumber | None:
    """The printed total of the rows the number stands among: rows right above one another whose amounts add up to the next row's.
    Amounts are held together by their place from the right end of the row, as codes such as "CCM 3.7" stand before them."""
    rows = [[m for m in row if not m.percent] for _, row in groupby(page, key=lambda m: (m.above, m.below))]
    at = next((i for i, row in enumerate(rows) if any(m is n for m in row)), None)
    if at is None:
        return None
    from_right = next(k for k, m in enumerate(reversed(rows[at])) if m is n)
    column = [row[-1 - from_right] if len(row) > from_right else None for row in rows]
    for end in range(at + 1, min(at + MOST_ROWS, len(rows))):
        if (total := column[end]) is None or total.value < SMALLEST_TOTAL:
            continue
        added = 0.0
        for start in range(end - 1, max(end - MOST_ROWS, -1), -1):
            if column[start] is None:
                break
            added += column[start].value
            if start <= at and end - start >= 2 and abs(added - total.value) <= 0.05 * (end - start + 1) and 0 < n.value < total.value:
                return total
    return None


def _row_label(n: PrintedNumber) -> str:
    return f"{n.above[-60:]} {n.left}".strip()[-140:]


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
        yield f"{UNNAMED} {n.text} name what is asked for; its row reads \"{n.left[-80:].strip()}\"."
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
    if not want.ahead and AHEAD.search(_SAVED.sub(" ", beside) if _SAVED.search(want.field.name) else beside):
        yield f"{n.text} may be a target or a base year and not the figure of the year: \"{beside.strip()}\"."
