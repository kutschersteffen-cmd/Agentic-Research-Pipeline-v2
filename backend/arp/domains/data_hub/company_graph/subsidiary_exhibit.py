"""Reads the list of subsidiaries in an annual report: Exhibit 21 of a 10-K, Exhibit 8 of a 20-F. By rule, without a model. A line
counts only when it gives a name and a place, so a list in a form this does not know comes back empty, never half guessed."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from arp.core.regions import COUNTRY_NAMES

_US_STATES = ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington", "Wisconsin", "Wyoming"] + [
    "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Rhode Island", "South Carolina",
    "South Dakota", "District of Columbia"]
_KNOWN_PLACE = re.compile(rf"\b({'|'.join(map(re.escape, [*COUNTRY_NAMES, *_US_STATES, 'England', 'Scotland', 'Korea', 'USA', 'UK']))})\b"
                          r"|\bU\.\s?[SK]\.|^[A-Z]{2}$")
_BLANK = re.compile(r"[\s\u200b\ufeff\xa0]+")
_FOOTNOTE = re.compile(r"\s*(\(\s*[\da-z]{1,2}\s*\)|\*+|[†‡§¹²³]+)\s*$")
_HEADING = re.compile(
    r"jurisdiction|incorporat(ion|ed)|organi[sz](ation|ed)|formation|domicile|laws of|state or|country|registered office|ownership|"
    r"^(entity |legal |company |name)|name of|^names?$|^subsidiar(y|ies)|percent", re.I)
_PLACE = re.compile(r"[A-Za-zÀ-ž][^%\d:]{1,69}$")
_NAME_THEN_PLACE = (
    re.compile(r"^(?P<name>.+?)\s*[–—-]\s*an? (?P<place>[A-Z][\w. ]+?)\s+(?=[a-z]).*$"),  # Example Inc. – a Delaware corporation
    re.compile(r"^(?P<name>.+?),\s*an? (?P<place>[A-Z][\w. ]+?)\s+(?=[a-z]).*$"),  # Example Inc., a Delaware corporation
    re.compile(r"^(?P<name>.+?)\s*\((?P<place>[A-Z][^()\d]{1,40})\)$"),  # Example Power LLC (Ohio)
)
_LETTER = re.compile(r"[^\W\d_]")
_WIDE_GAP = re.compile(r"(?:\xa0|\s){3,}|\t")

Row = tuple[str, str]  # name, place


def _clean(text: str) -> str:
    text = _BLANK.sub(" ", text).strip()
    while (shorter := _FOOTNOTE.sub("", text)) != text:
        text = shorter
    return text


def _lines(cell: Tag) -> list[str]:
    """The lines a reader sees in one cell: each block (`p`, `div`) or line break starts one."""
    for br in cell.find_all("br"):
        br.replace_with("\n")
    blocks = [b for b in cell.find_all(["p", "div"]) if not b.find(["p", "div"])]
    texts = [b.get_text() for b in blocks] if len(blocks) > 1 else cell.get_text().split("\n")
    return [t for text in texts if (t := _clean(text))]


def _pair(name: str, place: str) -> Row | None:
    if _HEADING.search(place) or _HEADING.search(name) and not place or not _PLACE.match(place) or len(name) < 2:
        return None
    return (name, place) if _LETTER.search(name) else None


def _split(line: str) -> Row | None:
    """A line that holds name and place together."""
    parts = [_clean(p) for p in _WIDE_GAP.split(line.strip()) if _clean(p)]
    if len(parts) == 2:
        return _pair(*parts)
    text = _clean(line)
    for pattern in _NAME_THEN_PLACE:
        if found := pattern.match(text):
            return _pair(_clean(found["name"]), _clean(found["place"]))
    name, _, place = text.rpartition(",")  # Example Homes, LLC, Oklahoma
    return _pair(name.strip(), place.strip()) if name and _KNOWN_PLACE.fullmatch(place.strip()) else None


def _table_rows(table: Tag) -> list[Row]:
    rows: list[Row] = []
    for tr in table.find_all("tr"):
        cells = [lines for td in tr.find_all(["td", "th"]) if not td.find("table") and (lines := _lines(td))
                 and _LETTER.search(lines[0])]  # a running number or a percentage is no name
        if len(cells) == 1:
            rows += [row for line in cells[0] if (row := _split(line))]
        elif len(cells) > 1:
            names = cells[0]
            places = next((c for c in cells[1:] if _PLACE.match(c[0])), [])
            if len(names) == len(places):  # one line each, or one cell that lists several entities line by line
                rows += [row for pair in zip(names, places, strict=True) if (row := _pair(*pair))]
            elif len(places) == 1:  # a long name broken over two lines
                rows += [row] if (row := _pair(" ".join(names), places[0])) else []
    known = sum(bool(_KNOWN_PLACE.search(place)) for _, place in rows)
    return rows if known * 2 >= len(rows) else []  # else a table of former or trade names


def read_subsidiary_list(html: bytes) -> list[Row]:
    """The (name, place) of every subsidiary the exhibit lists, in its order, each once."""
    soup = BeautifulSoup(html, "lxml")
    in_tables = [row for table in soup.find_all("table") for row in _table_rows(table)]
    blocks = [b for b in soup.find_all(["p", "div"]) if not b.find(["p", "div", "table"])]
    in_text = [row for line in ([b.get_text() for b in blocks] or soup.get_text().split("\n")) if (row := _split(line))]
    return list(dict.fromkeys(max(in_tables, in_text, key=len)))
