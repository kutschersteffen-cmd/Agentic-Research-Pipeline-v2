"""Layer 2 checks: numbers against the cited span, caption scale, table row label (E35).

A citation inside a parsed table carries ``Citation.table_ref``: its unit note or caption
gives the scale and its row label is the row checked. Without one (no table structure, as
for non-Docling formats), captions are read from the text before the span and the row is
the span's text line. The heading of a column is judged by `arp.extraction.special_cases`.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

from arp.core.whole_numbers import SPACES, spaced_thousands, whole_numbers
from arp.normalise.locale import parse_number as _parse_number
from arp.normalise.units import lookup_scale
from arp.schemas.datapoints import (
    CheckOutcome,
    CheckResult,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    Severity,
    ValueState,
)

NUMERIC_TYPES = {FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE}
# One separator at a time, so a table row's double-space column gap splits numbers.
_NUM_RE = re.compile(rf"[(\-−]?\d+(?:[.,'{SPACES}]\d+)*\)?")
_SIGNED = {p: re.compile(rf"[(\-−]?{whole_numbers(p).pattern}\)?") for p in (True, False)}
_CURRENCY = re.compile(r"\b(?:USD|EUR|GBP|CHF|JPY|CNY|AUD|CAD)\b|[$€£¥]")
_WORDS = ["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]  # no "one": "one of our"
_SPELLED = re.compile(rf"\b(?:{'|'.join(_WORDS)})\b", re.IGNORECASE)
STEM = 7  # letters: "allocated" and "allocation" begin alike
_COMMON = {"amount", "total", "share", "year", "value", "number", "used", "with"}
_OPPOSITE = re.compile(r"\b(?:un|in|dis|de|re|non[- ]?|not (?:\w+ )?|nicht )$", re.IGNORECASE)
_IN_SCALE = re.compile(r"\bin\s+(\S+)", re.I)
_RULE = re.compile(r"\|\s*:?-{3}")  # the line below a table's headings
_HAS_A_WORD = re.compile(r"[^\W\d_]{3}")
_BESIDE_A_NUMBER = re.compile(r"\d[.,]\d+\s*[^\W\d_]+")  # not the "'000 tonnes" of a scale
_PAREN = re.compile(r"\(([^)]*)\)")


def parse_number(text: str) -> float | None:
    return _parse_number(text)[0]


def numbers_in(text: str) -> list[float]:
    return [v for m in _NUM_RE.finditer(text) if (v := parse_number(m.group())) is not None]


def candidates(text: str, plain_space: bool | None = True) -> list[float]:
    """The numbers written in `text`, each one whole: "3 700 000" is neither 3 nor 700. `plain_space`: whether the
    document sets thousands apart by a plain space (`spaced_thousands`). With None (not known), "100 114" can be
    100114 or 100 with mark 114, and counts as neither."""
    if plain_space is None:
        apart = candidates(text, False)
        return [n for n in candidates(text) if n in apart]
    found = _SIGNED[plain_space].finditer(text)
    return [v for m in found if (v := parse_number(m.group())) is not None]


def spelled_out(text: str) -> list[float]:
    """The small numbers a text writes as a word: "a three-year period", "two times"."""
    return [float(_WORDS.index(w.casefold()) + 2) for w in _SPELLED.findall(text)]


def _line_scale(line: str) -> float | None:
    words = [m.group(1) for m in _IN_SCALE.finditer(line)]
    for p in _PAREN.finditer(line):
        words += p.group(1).split()
    for w in words:
        hit = lookup_scale(w.strip(".,;:()"))
        if hit and (not hit[1] or _CURRENCY.search(line)):
            return hit[0]
    return None


def caption_scale(doc_text: str, char_start: int, window: int = 600) -> tuple[float, str] | None:
    for line in reversed(doc_text[max(0, char_start - window) : char_start].splitlines()):
        factor = _line_scale(line)
        if factor is not None:
            return factor, line.strip()
    return None


def _result(check_id: str, severity: Severity, outcome: CheckOutcome, detail: str = "") -> list[CheckResult]:
    return [CheckResult(check_id=check_id, layer=2, outcome=outcome, severity=severity, detail=detail)]


def _grounded(field: ExtractedField):
    return [c for c in field.citations if c.grounded and c.span_text]


def check_number_in_span(spec: FieldDefinition, field: ExtractedField, ctx) -> list[CheckResult]:
    cid, na = "numeric.in_span", CheckOutcome.NOT_APPLICABLE
    cits = _grounded(field)
    if spec.data_type not in NUMERIC_TYPES or field.value_state != ValueState.FOUND or not cits:
        return _result(cid, Severity.BLOCK, na)
    expected = parse_number(field.raw_value_text or "")
    if expected is None:
        if isinstance(field.value, bool) or not isinstance(field.value, (int, float)):
            return _result(cid, Severity.BLOCK, na)
        expected = float(field.value)
    found: list[float] = []
    for c in cits:
        doc = ctx.documents_by_id.get(c.doc_id)
        found += [*candidates(c.span_text, spaced_thousands(doc.full_text) if doc else None), *spelled_out(c.span_text)]
    ok = any(math.isclose(abs(expected), abs(n), rel_tol=1e-9) for n in found)
    return _result(cid, Severity.BLOCK, CheckOutcome.PASS if ok else CheckOutcome.FAIL,
                   "" if ok else f"value {expected:g} not in grounded span")


def check_caption_scale(spec: FieldDefinition, field: ExtractedField, ctx) -> list[CheckResult]:
    cid, na = "numeric.caption_scale", CheckOutcome.NOT_APPLICABLE
    cits = _grounded(field)
    if spec.data_type == FieldDataType.PERCENTAGE or not cits or cits[0].char_start is None:
        return _result(cid, Severity.WARN, na)
    ref = cits[0].table_ref
    ref_text = ref and (ref.unit_note or ref.caption)
    scale_text = _BESIDE_A_NUMBER.sub(" ", ref_text) if ref_text else ""  # the "bn" of "a total of 2.75 bn" belongs to that number
    if ref_text and (factor := _line_scale(f"({scale_text})")) is not None:  # every word a candidate
        cap = factor, ref_text
    else:
        doc = ctx.documents_by_id.get(cits[0].doc_id)
        cap = caption_scale(doc.full_text, cits[0].char_start) if doc else None
    if cap is None:
        return _result(cid, Severity.WARN, na)
    factor, text = cap
    if spec.data_type != FieldDataType.CURRENCY_AMOUNT and (
        spec.data_type not in NUMERIC_TYPES or spec.unit and _CURRENCY.search(text) and not _CURRENCY.search(spec.unit)
    ):
        return _result(cid, Severity.WARN, na)  # the scale of the table's amounts, not of its tonnes and names
    applied = field.scale_applied or 1.0
    if factor == applied:
        return _result(cid, Severity.WARN, CheckOutcome.PASS)
    return _result(cid, Severity.WARN, CheckOutcome.FAIL,
                   f"caption {text!r} implies scale {factor:g}, scale_applied is {applied:g}")


def telling_words(name: str) -> list[str]:
    """The words of a field's name that tell it from other fields: "Allocated" of "Allocated amount"; all when each is a common one."""
    words = re.findall(r"[^\W\d_]{4,}", name)
    return [w for w in words if w.casefold() not in _COMMON] or words


def says(text: str, word: str) -> bool:
    """Whether the text has the word, not its opposite ("allocated" is not in "unallocated" or "not yet allocated") and, for a word
    as short as a unit, not a longer one ("MW" is not in "MWh")."""
    end = r"(?!\w)" if len(word) < 4 else ""
    return any(not _OPPOSITE.search(text, 0, m.start()) for m in re.finditer(re.escape(word) + end, text, re.IGNORECASE))


def _in_any_form(phrase: str) -> str:
    """"use of proceeds" -> "use of proceed": the last word can end otherwise."""
    first, _, last = phrase.rpartition(" ")
    return f"{first} {last[:STEM]}".strip()


def _place_in_table(text: str, start: int, end: int) -> tuple[str, str]:
    """Of a table written with "|": the heading above the cell that text[start:end] ends in, and the name of its row. A row without
    a name goes on under the nearest named one above it. Nothing outside such a table."""
    top = text.rfind("\n", 0, start) + 1
    column = text[top:end].rstrip("| \n").count("|")
    lines = [*text[:top].splitlines(), text[top:end]]
    name = ""
    while lines and lines[-1].startswith("|"):
        line = lines.pop()
        if _RULE.match(line):
            cells = lines[-1].split("|") if lines else []
            return cells[column].strip() if column < len(cells) else "", name
        name = name or next((c.strip() for i, c in enumerate(line.split("|")) if i != column and _HAS_A_WORD.search(c)), "")
    return "", ""


def _heads_the_column(spec: FieldDefinition, heading: str) -> bool:
    """A heading names the field by a search word that heads few other columns or by all of its name: "Total" or one word of the name,
    such as "Compensation", heads many."""
    words = [w for w in telling_words(spec.name) if w.casefold() not in _COMMON]
    return (says(heading, spec.name) or any(says(heading, k) for k in spec.seed_keywords if len(k) >= STEM and k.casefold() not in _COMMON)
            or bool(words) and all(says(heading, w[:STEM]) for w in words))


def names_another(spec: FieldDefinition, text: str, fields: Iterable[FieldDefinition]) -> str | None:
    """The other numeric field that a text clearly names, by a search word that is no unit or by all of its name; None when the
    text names this field in any way. A year is only mistaken for another year: "by 90 % by 2050" is no target year of 90."""
    if any(says(text, w) for w in (*map(_in_any_form, spec.seed_keywords), *(w[:STEM] for w in telling_words(spec.name)))):
        return None
    for other in fields:
        name = [w[:STEM] for w in telling_words(other.name) if w.casefold() not in _COMMON]
        searched = [_in_any_form(k) for k in other.seed_keywords if len(k) >= STEM]
        if other.field_id != spec.field_id and other.data_type in NUMERIC_TYPES and (other.unit == "year") == (spec.unit == "year") and (
                any(says(text, w) for w in searched) or name and all(says(text, w) for w in name)):
            return other.name
    return None


def check_row_label(spec: FieldDefinition, field: ExtractedField, ctx) -> list[CheckResult]:
    cid, na = "numeric.row_label", CheckOutcome.NOT_APPLICABLE
    if spec.data_type in (FieldDataType.BOOLEAN, FieldDataType.ENUM, FieldDataType.STRING, FieldDataType.DATE):
        return _result(cid, Severity.WARN, na)  # prose quotes for these have no table row to match
    cits = [c for c in _grounded(field) if c.char_start is not None and c.char_end is not None]
    doc = ctx.documents_by_id.get(cits[0].doc_id) if cits else None
    if doc is None:
        return _result(cid, Severity.WARN, na)
    t, c, form = doc.full_text, cits[0], None
    if spec.unit == "year" and not c.table_ref and not t[t.rfind("\n", 0, c.char_start) + 1:].startswith("|"):
        return _result(cid, Severity.WARN, na)  # a sentence says what its year is for, seldom in the words of the field
    if c.table_ref and c.table_ref.row_label:
        line, form = c.table_ref.row_label, STEM  # a sentence says too much for any form of a word to count
    else:
        line = t[t.rfind("\n", 0, c.char_start) + 1 : (t.find("\n", c.char_end) if t.find("\n", c.char_end) >= 0 else len(t))]
        if len(numbers_in(line)) < 2:
            return _result(cid, Severity.WARN, na)
    low, name = line.casefold(), field.object_name or ""  # a row of a site or project table is labelled with the object's name
    of_object = re.findall(r"[^\W\d_]{4,}", name) + re.findall(r"[A-Z]{2}[A-Z0-9]{9}\d", name)  # a bond's row starts with its ISIN
    said = f"{low} {c.span_text}"  # the cell can say what it is: "three times base salary"; whose it is only its row says
    if any(says(said, k) for k in spec.seed_keywords) or any(says(said, w[:form]) for w in telling_words(spec.name)) or any(w.casefold() in low for w in of_object):
        return _result(cid, Severity.WARN, CheckOutcome.PASS)
    heading, row_name = _place_in_table(t, c.char_start, c.char_end)
    if c.table_ref and _HAS_A_WORD.search(c.table_ref.row_label or ""):
        row_name = c.table_ref.row_label
    for h in filter(None, (c.table_ref and c.table_ref.col_label, heading)):
        # another row or column can be a part, or another person's: with an object, one of the two names it; without one, the row has no name
        in_place = any(w.casefold() in f"{row_name} {h}".casefold() for w in of_object) if name else not row_name
        if in_place and _heads_the_column(spec, h):
            return _result(cid, Severity.WARN, CheckOutcome.PASS)
    return _result(cid, Severity.WARN, CheckOutcome.FAIL, f"row {line.strip()!r} has no label matching {spec.name!r}")
