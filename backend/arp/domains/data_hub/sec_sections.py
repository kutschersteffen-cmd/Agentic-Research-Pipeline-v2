"""The narrative sections of an annual report to SEC, found in its plain text: business, risk factors, legal proceedings and management's
discussion (spec sec-filings). A section is the filing's own text between two offsets, never a summary."""

from __future__ import annotations

import re
from itertools import accumulate
from typing import Literal, NamedTuple, get_args

from arp.ingestion.risk_section import find_risk_section

SectionName = Literal["business", "risk_factors", "legal_proceedings", "management_discussion"]
SECTIONS: tuple[SectionName, ...] = get_args(SectionName)
# The item of the form that holds each section, and the items one of which follows it. The risk factors of a 20-F have a finder of their own.
_ITEMS: dict[str, dict[SectionName, tuple[str, tuple[str, ...]]]] = {
    "10-K": {"business": ("1", ("1A", "1B", "1C", "2", "3")), "risk_factors": ("1A", ("1B", "1C", "2", "3")),
             "legal_proceedings": ("3", ("4", "5", "6", "7")), "management_discussion": ("7", ("7A", "8", "9"))},
    "20-F": {"business": ("4", ("4A", "5")), "management_discussion": ("5", ("6", "7"))},
}
_LONGEST = 400_000  # a longer span has missed its end (Citigroup has no item headings)
_SHORTEST: dict[SectionName, int] = {"business": 3000, "risk_factors": 2000, "legal_proceedings": 0, "management_discussion": 3000}
_ONLY_A_HEADING = 60  # characters; such a pointer names no place (Expedia: "Item 1A. Risk Factors")


class Section(NamedTuple):
    name: SectionName
    status: Literal["found", "elsewhere", "not_found"]  # elsewhere: the item only names the place ("see Note 12", "incorporated by reference")
    text: str = ""
    start: int = 0


class _Line(NamedTuple):
    offset: int
    text: str


def sections(text: str, form: str) -> list[Section]:
    """Every section of SECTIONS, in that order. `form` is the form as SEC names it, such as `10-K/A`."""
    form = form.removesuffix("/A").replace("10-KT", "10-K")
    items = _ITEMS.get(form)
    if items is None:  # a 40-F has its content in exhibits
        return [Section(name, "not_found") for name in SECTIONS]
    lines = _lines(text)
    headings = _item_headings(lines)
    if form == "20-F":
        headings = _without_subsections(lines, headings)
    spans = {name: _item_span(headings, *item) for name, item in items.items()}
    for name in _TITLES:  # JPMorgan's Item 7 only names the pages, the section itself stands under its title
        if _length(spans[name]) < _SHORTEST[name] and (form, name) != ("20-F", "business"):  # there "Business" is the title of many things
            spans[name] = max(spans[name], _titled_span(lines, name), key=_length)
    if form == "20-F":
        spans["risk_factors"] = _risk_span_of_20_f(text, lines, headings)
    elif _length(spans["risk_factors"]) < _SHORTEST["risk_factors"]:
        spans["risk_factors"] = find_risk_section(text)
    return [_section(text, name, spans.get(name)) for name in SECTIONS]


def _section(text: str, name: SectionName, span: tuple[int, int] | None) -> Section:
    if not span or not 0 < _length(span) <= _LONGEST:
        return Section(name, "not_found")
    words, short = text[slice(*span)].strip(), _length(span) < _SHORTEST[name]
    if short and len(words) < _ONLY_A_HEADING:
        return Section(name, "not_found")
    return Section(name, "elsewhere" if short else "found", words, span[0])


def _length(span: tuple[int, int] | None) -> int:
    return span[1] - span[0] if span else 0


def _lines(text: str) -> list[_Line]:
    """The lines with text, without the marks of headings and table rows."""
    lines = text.split("\n")
    offsets = accumulate((len(line) + 1 for line in lines), initial=0)
    return [_Line(offset, line.strip().strip("#*|").strip()) for offset, line in zip(offsets, lines, strict=False) if line.strip()]


_ITEM = re.compile(r"^(?:part\s+[ivx]+[\s.,:|–—-]*)?items?\s*(\d{1,2})\s*\.?\s*([a-c](?![a-z]))?(?=[\s.:|–—)-]|$)[\s.:|–—)-]*", re.I)
_SECOND_ITEM = re.compile(r"(?:and|&|,)\s*(?:items?\s*)?\d{1,2}\.?\s*(?:[a-c](?![a-z]))?[\s.:|–—-]*", re.I)  # "Items 1 and 2. Business and Properties"
_PAGE = re.compile(r"[ivx\d\s,|–-]+$", re.I)
# "see / Item 7 of ...": a cross-reference that a line break makes look like a heading.
_GOES_ON = re.compile(r"(for|on|in|of|to|the|which|as|or|under|above|below|herein|is|are)\b|[,;)”]")
_LEADS_IN = re.compile(r"(\b(the|in|and|or|see|to|our|under|of|with|this|heading|also|by|from|section|part|within)\s*[“\"]?|[,“(])$", re.I)


def _item_headings(lines: list[_Line]) -> list[tuple[int, str]]:
    """Offset and item, such as `7A`, of every line that opens an item: no contents row, no cross-reference."""
    found = []
    for i, (offset, line) in enumerate(lines):
        item = _ITEM.match(line)
        if not item or len(line) > 250:
            continue
        title = _SECOND_ITEM.sub("", line[item.end():], count=1) if _SECOND_ITEM.match(line, item.end()) else line[item.end():]
        after = i + 1 if title else i + 2  # the line below the title, which may have a line of its own
        contents_row = "|" in line and re.search(r"\d\s*$", title) or after < len(lines) and _PAGE.match(lines[after].text)
        if not contents_row and not _GOES_ON.match(title) and not (i and _LEADS_IN.search(lines[i - 1].text)):
            found.append((offset, item[1] + (item[2] or "").upper()))
    return found


_SUBSECTION = re.compile(r"\D*\d+[\s.(]*([A-K])\b")


def _without_subsections(lines: list[_Line], headings: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """The items of a 20-F. There "Item 4.A" is the first subsection of Item 4 (Shinhan, POSCO), and 4A is an item of its own only as
    "Unresolved Staff Comments"; the later subsections open nothing."""
    at = {line.offset: i for i, line in enumerate(lines)}
    out = []
    for offset, name in headings:
        i, number = at[offset], name.rstrip("ABC")
        letter = _SUBSECTION.match(lines[i].text)
        if number == "4" and "unresolved" in " ".join(line.text for line in lines[i:i + 2])[:160].lower():
            out.append((offset, "4A"))
        elif not letter or letter[1] == "A":
            out.append((offset, number))
    return out


def _item_span(headings: list[tuple[int, str]], item: str, ends: tuple[str, ...]) -> tuple[int, int] | None:
    """The longest stretch from a heading of the item to the next heading of an item that follows it in the form. Others in between are
    ignored: a cross-reference to Item 18, or "Item 1: Financial Statements" in the back of Realty Income's report, whose next is Item 9."""
    spans = []
    for i, (start, name) in enumerate(headings):
        if name == item and (end := next((later for later, other in headings[i + 1:] if other in ends), None)):
            spans.append((start, end))
    return max((s for s in spans if _length(s) <= _LONGEST), key=_length, default=None)


_ITEM_3D = re.compile(r"item\s*3\W*d\W*risk factors\W*$", re.I)


def _risk_span_of_20_f(text: str, lines: list[_Line], headings: list[tuple[int, str]]) -> tuple[int, int] | None:
    """The risk factors, when they stand under Item 3 or run up to Item 4. The end the shared finder gives is not used: outside a 10-K it
    may be a running page header ("Corporate governance", ASML) or a wrapped line ("outlook) from Standard & Poor's")."""
    span = find_risk_section(text)
    if span and not re.match(r"\W*(D\W*)?risk factors", text[span[0]:], re.I):  # "Principal risks" in the report to the home market
        span = None
    start = span[0] if span else next((line.offset for line in lines if _ITEM_3D.match(line.text)), None)
    if start is None:
        return None
    end = next((offset for offset, name in headings if name == "4" and offset > start), None)
    under_item_3 = [name for offset, name in headings if offset <= start][-1:] == ["3"]
    return (start, end) if end and (under_item_3 or not span or abs(end - span[1]) < 5) else None


_TITLES: dict[SectionName, re.Pattern[str]] = {
    "business": re.compile(r"(our |the |description of )?business$", re.I),
    "management_discussion": re.compile(
        r"management[’']s discussion (and|&) analysis(\s+of(\s+financial condition(\s+and results of operations)?)?)?$", re.I),
}
_TITLES_AFTER: dict[SectionName, re.Pattern[str]] = {
    "business": re.compile(r"(risk factors|unresolved staff|properties|legal proceedings|cybersecurity|executive officers|management[’']s discussion (and|&) analysis)\b", re.I),
    "management_discussion": re.compile(
        r"(quantitative and qualitative disclosures? about|reports? of independent|management[’']s (annual )?report|statement of management|"
        r"consolidated (statements?|balance sheets?)|financial statements and supplementary|controls and procedures|selected financial data|risk factors$)", re.I),
}


def _titled_span(lines: list[_Line], name: SectionName) -> tuple[int, int] | None:
    """The longest stretch from the section's title on a line of its own to a title that follows it in annual reports."""
    alone = [line for line, after in zip(lines, [*lines[1:], _Line(0, "")], strict=True)
             if len(line.text) < 110 and line.text[:1].isupper() and "|" not in line.text and not (after.text and _PAGE.match(after.text))]
    ends = [line.offset for line in alone if _TITLES_AFTER[name].match(line.text)]
    spans = [(line.offset, end) for line in alone if _TITLES[name].match(line.text)
             if (end := next((e for e in ends if e > line.offset), None))]
    return max(spans, key=_length, default=None)
