"""The step between reading the tables and settling a value: which known special case a value is, what the rule for it says, and
what waits for a person. Every kind stands in `KINDS`; a new one is an entry there, its `_find` function and a test in
`test_special_cases.py`, which refuses a kind without one. The rules know no issuer and call no model, and none of them changes
or adds a value: it is kept with its kind, or stopped."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from arp.checks.numeric import candidates, names_another
from arp.extraction.fact_rows import Row
from arp.extraction.number_checks import prints
from arp.normalise.value import NUMERIC
from arp.schemas.datapoints import FieldDefinition, SpecialCase
from arp.schemas.review import ReasonCode

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
MAX_LABEL_WORDS = 30  # a longer line is a paragraph, which names many things beside the number's own
MAX_CELL_WORDS = 8  # a longer text with two numbers is a sentence, not a cell
_YEAR = r"(?:19|20)\d\d"
_ASIDE = re.compile(r"\([^)]*\b\d{1,2}\)")  # "(Stage 1)", "(2)"
_AMOUNT = re.compile(rf"(?<![\w.,/-])(?!{_YEAR}(?![\d.,]))(?!\d+[-/])(?:\d{{1,3}}(?:[ \u00a0\u202f]\d{{3}})+(?!\d)|\d[\d.,'’]*)")  # no year, no date, no code
_YEAR_BEFORE = re.compile(rf"\b({_YEAR})\s*[:=]\s*(?:[€$£¥]|[A-Z]{{3}})?\s*$")  # "2024 : 1,234", "2024: EUR 1,234"


@dataclass(frozen=True)
class Kind:
    name: str  # as a reviewer reads it
    rule: str  # what is done where the page decides
    otherwise: str  # what happens where it does not
    find: Callable[[Row, list[FieldDefinition]], Iterator[tuple[bool, str]]]  # (needs a person, what was seen)
    reason: ReasonCode = ReasonCode.CHECK_FAILED  # of a value that waits


def special_cases(row: Row, fields: Iterable[FieldDefinition]) -> list[SpecialCase]:
    """Every special case of a number. One that no kind explains although the readings differ is `unknown`."""
    if row.fact.field.data_type not in NUMERIC:
        return []
    fields = list(fields)
    cases = [SpecialCase(kind=kind, needs_person=person, detail=detail)
             for kind, k in KINDS.items() if kind != UNKNOWN for person, detail in k.find(row, fields)]
    if not any(c.needs_person for c in cases):
        cases += [SpecialCase(kind=UNKNOWN, needs_person=person, detail=detail) for person, detail in KINDS[UNKNOWN].find(row, fields)]
    return cases


# --- the kinds -------------------------------------------------------------------------------------------------------


def _numbers_in_one_cell(row: Row, _) -> Iterator[tuple[bool, str]]:
    value, year = row.fact.typed.value, row.fact.draft.year
    shared = [cell for cell in row.cells if _holds_several(cell.text)]
    if not shared:
        return
    said = {y for cell in shared if (y := _year_of(value, cell.text, cell.heading))}
    cells = " / ".join(repr(cell.text) for cell in shared)
    if said and year and year not in said:
        yield True, f"The cell {cells} gives this number for {', '.join(map(str, sorted(said)))}, the reading says {year}."
    elif said or row.confirmed or row.twin:
        chosen = "the year printed for it is the year of the value" if said else "both readings chose this one"
        yield False, f"The cell {cells} holds more than this number; {chosen}."
    else:
        yield True, f"The cell {cells} holds more than this number, and only one reading chose it."


def _holds_several(text: str) -> bool:
    amounts = _AMOUNT.findall(_ASIDE.sub("", text))
    return len(text.split()) <= MAX_CELL_WORDS and (len(amounts) > 1 or bool(amounts and re.search(rf"\b{_YEAR}\s*[:=]", text)))


def _year_of(value: float, text: str, heading: str) -> int | None:
    """The year a cell gives one of its numbers: printed before it, or the heading has one year for each number."""
    amounts = list(_AMOUNT.finditer(text))
    at = next((i for i, m in enumerate(amounts) if any(math.isclose(abs(value), abs(n), rel_tol=1e-9) for n in candidates(m[0]))), None)
    if at is None:
        return None
    if before := _YEAR_BEFORE.search(text[:amounts[at].start()]):
        return int(before[1])
    years = re.findall(rf"\b{_YEAR}\b", heading)
    return int(years[at]) if len(years) == len(amounts) > 1 else None


def _same_row_in_two_tables(row: Row, _) -> Iterator[tuple[bool, str]]:
    fact, page = row.fact, row.fact.citation.page
    if fact.also_on_page:
        yield False, f"Page {fact.also_on_page} has a row of this name with another value; each is kept as its own."
    other = next((o.citation.page for o, _ in row.others if page and o.citation.page not in (None, page)), None)
    if other and row.in_conflict:
        yield True, f"The other reading took its value from a row of this name on page {other}."


def _label(text: str | None, value: float | str | bool | None) -> str:
    """The text; of a paragraph only the sentence that prints the number, or nothing when that is as long as a paragraph itself."""
    if not text or len(text.split()) <= MAX_LABEL_WORDS:
        return text or ""
    of_number = (s for s in _SENTENCE_END.split(text) if isinstance(value, float | int) and prints(s, abs(value)))
    return next((s for s in of_number if len(s.split()) <= MAX_LABEL_WORDS), "")


def _other_metric(row: Row, fields: list[FieldDefinition]) -> Iterator[tuple[bool, str]]:
    if row.label:
        return  # the text beside the number names this field
    for place, text in (("heading above", row.heading), ("text beside", row.beside), ("row of", row.line)):
        if (text := _label(text, row.fact.typed.value)) and (another := names_another(row.fact.field, text, fields)):
            yield True, f"The {place} the number, {text!r}, is about {another}, not {row.fact.field.name}."
            return


def _against_the_page(question: str, answer: str | None, kept: str) -> Callable:
    """The page answers a question against the reading; or both say the answer that makes the number a special one."""
    def find(row: Row, _) -> Iterator[tuple[bool, str]]:
        if question in row.contradicted:
            yield True, row.contradicted[question]
        elif answer and row.fact.answers.get(question) == answer:
            yield False, kept
    return find


def _whole_pool(row: Row, _) -> Iterator[tuple[bool, str]]:
    if row.fact.answers.get("level") == "portfolio":
        yield False, "It stands for all bonds of the report together, never for one of them."


def _total_and_parts(row: Row, _) -> Iterator[tuple[bool, str]]:
    if row.others and row.is_sum_of_others:
        yield False, "The other values of this name add up to this one: it is their total."


def _table_does_not_add_up(row: Row, _) -> Iterator[tuple[bool, str]]:
    if row.fits_as is not None:
        yield True, f"The table adds up to its printed total only with {row.fits_as:,g} here."


def _unit(row: Row, _) -> Iterator[tuple[bool, str]]:
    typed = row.fact.typed
    if ReasonCode.CHECK_FAILED in typed.reasons:
        yield True, " ".join(typed.notes)
    elif typed.fx_rate:
        yield False, f"Printed in {typed.unit}, converted with the rate {typed.fx_rate_ref}."
    elif typed.canonical_value is not None and not math.isclose(typed.canonical_value, float(typed.value) * (typed.scale_applied or 1), rel_tol=1e-9):
        yield False, f"Printed in {typed.unit}, converted to {typed.canonical_unit}."


def _number_spelling(row: Row, _) -> Iterator[tuple[bool, str]]:
    if ReasonCode.NUMBER_LOCALE_AMBIGUOUS in row.fact.typed.reasons:
        yield True, "The number can be read with a thousands mark or a decimal mark."


def _unknown(row: Row, _) -> Iterator[tuple[bool, str]]:
    if row.in_conflict:
        yield True, "The two readings give different values and no known special case explains it."


UNKNOWN = "unknown"
KINDS: dict[str, Kind] = {
    "numbers_in_one_cell": Kind(
        "several numbers or years in one cell", "The year printed before the number, or the heading's year at the same place, has to be the value's year.",
        "Without a year both readings have to choose the same number.", _numbers_in_one_cell),
    "same_row_in_two_tables": Kind(
        "the same row name in two tables", "Each table's value is kept as its own, under the name or page that tells the tables apart.",
        "Readings from different tables wait for a person.", _same_row_in_two_tables, ReasonCode.CONFLICT),
    "other_metric": Kind(
        "the heading or row names another metric", "None: no value is moved to another field.", "The value waits for a person.", _other_metric),
    "whole_project": Kind(
        "a number for the whole loan or project", "The value keeps the answer \"whole project\" and is never taken for the financed part.",
        "A footnote or heading against the reading stops it.", _against_the_page("share", "whole_project", "It stands for the whole project, not for the financed part.")),
    "whole_pool": Kind(
        "a number for all bonds together", "The value keeps the answer \"portfolio\" and is never taken for one bond.",
        "A reading that does not say what the number stands for waits for a person.", _whole_pool),
    "several_years": Kind(
        "a total over several years", "The value keeps the answer \"total\" and is never taken for a yearly one.",
        "A footnote or heading against the reading stops it.", _against_the_page("span", "total", "It is a total over several years, not a yearly value.")),
    "expected_or_measured": Kind(
        "expected against measured", "None: only the page's own words count.", "A footnote or heading against the reading stops it.", _against_the_page("timing", None, "")),
    "total_and_parts": Kind(
        "a total and its parts under one name", "The value the others add up to is the total.", "Any other difference is a conflict.", _total_and_parts),
    "table_does_not_add_up": Kind(
        "a table that does not add up", "None: a printed number is never corrected.", "The value waits for a person, with the number that would fit.", _table_does_not_add_up),
    "unit": Kind(
        "a unit or currency to convert", "Every known spelling is converted, a currency with the rate of its year.",
        "An unknown or ambiguous unit waits for a person.", _unit),
    "number_spelling": Kind(
        "a number that can be read in two ways", "None: the document's other numbers did not settle it.", "The value waits for a person.",
        _number_spelling, ReasonCode.NUMBER_LOCALE_AMBIGUOUS),
    UNKNOWN: Kind("unknown", "None yet.", "A person decides; the case is counted until a kind is written for it.", _unknown, ReasonCode.CONFLICT),
}
