"""An Excel file of many rows, written directly: openpyxl takes most of a minute for the 240,000 vote lines."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from html import escape

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_STYLES = (
    f'<styleSheet xmlns="{_MAIN}"><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf xfId="0"/>'
    '<xf fontId="1" applyFont="1" xfId="0"/><xf numFmtId="164" applyNumberFormat="1" xfId="0"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
)
_DAY_ZERO = date(1899, 12, 30).toordinal()  # Excel counts days from here


class Bold(str):
    """A text in bold."""


@dataclass(frozen=True)
class Sheet:
    title: str
    widths: Sequence[int]  # of the columns, in characters
    rows: Iterable[Sequence[str | int | float | date | None]]  # texts without characters Excel files refuse
    header_rows: int = 1  # stay in view


def workbook(sheets: Sequence[Sheet]) -> bytes:
    texts: dict[str, int] = {}
    bodies = [_sheet(sheet, texts) for sheet in sheets]
    numbers = range(1, len(sheets) + 1)
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{_PACKAGE}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        + "".join(f'<Override PartName="/xl/{name}.xml" ContentType="{_TYPE}.{kind}+xml"/>' for name, kind in (
            ("workbook", "sheet.main"), ("styles", "styles"), ("sharedStrings", "sharedStrings"), *((f"worksheets/sheet{n}", "worksheet") for n in numbers))) + "</Types>",
        "_rels/.rels": _relations([("officeDocument", "xl/workbook.xml")]),
        "xl/_rels/workbook.xml.rels": _relations(
            [*(("worksheet", f"worksheets/sheet{n}.xml") for n in numbers), ("styles", "styles.xml"), ("sharedStrings", "sharedStrings.xml")]),
        "xl/workbook.xml": f'<workbook xmlns="{_MAIN}" xmlns:r="{_OFFICE}"><sheets>' + "".join(
            f'<sheet name="{escape(sheet.title)}" sheetId="{n}" r:id="rId{n}"/>' for n, sheet in enumerate(sheets, 1)) + "</sheets></workbook>",
        "xl/styles.xml": _STYLES,
        "xl/sharedStrings.xml": f'<sst xmlns="{_MAIN}">' + "".join(
            f'<si><t xml:space="preserve">{escape(text, quote=False)}</t></si>' for text in texts) + "</sst>",
        **{f"xl/worksheets/sheet{n}.xml": body for n, body in enumerate(bodies, 1)},
    }  # fmt: skip
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as book:
        for name, body in parts.items():
            book.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body)
    return out.getvalue()


def _relations(targets: list[tuple[str, str]]) -> str:
    return f'<Relationships xmlns="{_PACKAGE}/relationships">' + "".join(
        f'<Relationship Id="rId{n}" Type="{_OFFICE}/{kind}" Target="{target}"/>' for n, (kind, target) in enumerate(targets, 1)) + "</Relationships>"


def _sheet(sheet: Sheet, texts: dict[str, int]) -> str:
    """The cells; a text is stored once and named by its number in `texts`. An empty text leaves its cell out."""
    columns = [chr(65 + n) for n in range(len(sheet.widths))]  # up to 26 columns
    out = [
        f'<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="{sheet.header_rows}" '
        f'topLeftCell="A{sheet.header_rows + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>',
        *(f'<col min="{n}" max="{n}" width="{width}" customWidth="1"/>' for n, width in enumerate(sheet.widths, 1)), "</cols><sheetData>",
    ]  # fmt: skip
    for number, row in enumerate(sheet.rows, 1):
        out.append(f'<row r="{number}">')
        for column, value in zip(columns, row, strict=False):
            if isinstance(value, str):
                if value:
                    style = ' s="1"' if type(value) is Bold else ""
                    out.append(f'<c r="{column}{number}"{style} t="s"><v>{texts.setdefault(value, len(texts))}</v></c>')
            elif isinstance(value, date):
                out.append(f'<c r="{column}{number}" s="2"><v>{value.toordinal() - _DAY_ZERO}</v></c>')
            elif value is not None:
                out.append(f'<c r="{column}{number}"><v>{value}</v></c>')
        out.append("</row>")
    out.append("</sheetData></worksheet>")
    return "".join(out)
