"""A report as the flat run of blocks that Excel and Word show: title, lines, headings and tables (slice 3).
Writers draw it and the release check (slice 4) reads the file back against the same run, block by block."""

from __future__ import annotations

from dataclasses import dataclass

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from arp.reporting.standard.content import Cell, Picture, ReportContent, Table, cell_text, sentence_text, table_of


@dataclass(frozen=True)
class Block:
    kind: str  # "title", "text", "heading", "part" (a smaller heading), "picture" or "table"
    text: str = ""
    table: Table | None = None
    picture: Picture | None = None


def clean(text: str) -> str:
    """Text as a file can hold it: no control character that XML refuses."""
    return ILLEGAL_CHARACTERS_RE.sub("", text)


def blocks(content: ReportContent) -> list[Block]:
    out = [Block("title", content.title), Block("text", content.subtitle), Block("text", f"As of {content.as_of.isoformat()}")]
    for sec in content.sections:
        out.append(Block("part" if sec.part else "heading", sec.heading))
        out += [Block("text", sentence_text(s)) for s in sec.sentences]
        if sec.picture:
            out.append(Block("picture", picture=sec.picture))
        if (table := table_of(sec)) is not None:
            out.append(Block("table", table=table))
    if content.closing:
        out.append(Block("text", sentence_text(content.closing)))
    return out


def grid(table: Table) -> list[list[Cell | str]]:
    """The header row as text and then the rows as cells."""
    return [list(table.columns), *(list(r) for r in table.rows)]


def shown(cell: Cell | str) -> str:
    return cell if isinstance(cell, str) else cell_text(cell)

