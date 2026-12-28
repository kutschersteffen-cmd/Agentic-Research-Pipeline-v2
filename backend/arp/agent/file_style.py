"""The look of an answer's files: the light palette, the type and the tables of the app (DESIGN.md, Schneeweiß)."""
from __future__ import annotations

import re
import uuid
from pathlib import Path

import arp.reporting

INK, INK_2, LINE = "#071426", "#455B6E", "#E9E8EA"
GREEN, AMBER = "#1A7A2F", "#9A5218"  # checked; a person must look
SERIES = ["#7D8CA0", "#2A6FBB"]  # the greys and blues of the chat's charts (`palettes.ts`, App)
FONT = "Geist"  # Word and PDF carry the font with them
OFFICE_FONT = "Segoe UI"  # Excel and PowerPoint cannot: the nearest font that Office has
_STYLE = Path(arp.reporting.__file__).parent / "style"
_NUMBER_RE = re.compile(r"^(?:—|[-+−]?[\d.,]+(?: ?%| (?:of|von) \d+)?)$")


def rgb(color: str) -> str:
    """`#rrggbb` as Office files write it."""
    return color.lstrip("#").upper()


def number_columns(rows: list[list[str]]) -> list[bool]:
    """Per column of the body `rows`: it holds numbers, so it stands at the right. The first column names the row."""
    return [i > 0 and any(c not in ("", "—") for c in column) and all(not c or _NUMBER_RE.match(c) for c in column) for i, column in enumerate(zip(*rows, strict=True))]


def column_shares(rows: list[list[str]], characters: float = 95) -> list[float]:
    """The part of the table's width that each column gets: room for its longest word, and the rest of a line of so many
    characters to the columns with longer texts."""
    columns = list(zip(*rows, strict=True))
    words = [max((len(word) for cell in column for word in cell.split()), default=0) + 5 for column in columns]
    wanted = [max(min(max(len(cell) for cell in column), 40) + 5 - word, 0) for column, word in zip(columns, words, strict=True)]
    left = max(characters - sum(words), 0) / (sum(wanted) or 1)
    room = [word + left * more for word, more in zip(words, wanted, strict=True)]
    return [r / sum(room) for r in room]


def font_file(weight: int) -> bytes:
    return (_STYLE / "fonts" / "geist" / f"Geist-{weight}.ttf").read_bytes()


def mark_png() -> bytes:
    """The ARP mark in its light colours (`frontend/public/favicon.svg`, docs/BRAND.md)."""
    return (_STYLE / "mark.png").read_bytes()


def embed_fonts(doc) -> None:
    """Puts Geist into a Word file, so that it looks the same where the font is not installed (ECMA-376, part 4, 2.8.1:
    the first 32 bytes are XORed with the key of the font)."""
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn

    table = doc.part.part_related_by(RELATIONSHIP_TYPE.FONT_TABLE)
    slots = []
    for slot, weight in (("embedRegular", 400), ("embedBold", 600)):
        key, data = uuid.uuid5(uuid.NAMESPACE_URL, f"{FONT}-{weight}"), bytearray(font_file(weight))
        for i in range(32):
            data[i] ^= key.bytes[15 - i % 16]
        part = Part(PackURI(f"/word/fonts/font{weight}.odttf"), "application/vnd.openxmlformats-officedocument.obfuscatedFont", bytes(data), doc.part.package)
        rel = table.relate_to(part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font")
        slots.append(f'<w:{slot} r:id="{rel}" w:fontKey="{{{str(key).upper()}}}"/>')
    fonts = parse_xml(table.blob)
    fonts.append(parse_xml(f'<w:font {nsdecls("w", "r")} w:name="{FONT}"><w:altName w:val="Segoe UI"/><w:family w:val="swiss"/>{"".join(slots)}</w:font>'))
    from lxml import etree

    table._blob = etree.tostring(fonts, xml_declaration=True, encoding="UTF-8", standalone=True)
    settings = doc.settings.element
    before = [e for e in settings if e.tag in {qn(f"w:{n}") for n in ("writeProtection", "view", "zoom", "removePersonalInformation", "removeDateAndTime")}]
    settings.insert(len(before), OxmlElement("w:embedTrueTypeFonts"))
