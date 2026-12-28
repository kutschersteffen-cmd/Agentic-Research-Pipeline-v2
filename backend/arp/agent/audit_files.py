"""The audit trail of an answer as a file (spec agent-audit-trail). Excel holds every value, with each figure as a live formula
over the values it came from; Word, PDF, Markdown and text tell the same steps for reading; JSON is the stored trail itself."""
from __future__ import annotations

import html
import io
import re
from collections.abc import Callable, Iterator
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arp.agent.answer_export import cells_html, format_value, markdown_tables, page_html
from arp.agent.answer_files import add_sheet
from arp.agent.audit_model import AuditFigure, AuditStep, AuditTable, AuditTrail
from arp.agent.audit_words import BY, Words
from arp.agent.file_style import OFFICE_FONT

PAPER_ROWS = 40  # of one table in the files for reading
_PAGE_ROWS = 20  # on an A4 page
_PAGE_CELL = 160  # characters of a text in a table of a page; a published reason can fill half of one
_KIND = Literal["heading", "text", "note", "code", "table"]
Block = tuple[_KIND, Any]
_LANDSCAPE = 10.0  # inches of text on a page


def _words(trail: AuditTrail) -> Words:
    return Words(trail.language == "de")


def _time(at: str | None) -> str:
    return "" if at is None else at.replace("T", " ").replace("+00:00", " UTC")


def _about(trail: AuditTrail, say: Words) -> list[tuple[str, str]]:
    rows = [(say("Question", "Frage"), trail.question), (say("Use", "Verwendung"), say("Internal record for checking an answer, not for clients", "Interne Aufzeichnung zum Prüfen einer Antwort, nicht für Kunden")),
            (say("Asked by", "Gefragt von"), trail.asked_by), (say("Asked at", "Gefragt am"), _time(trail.asked_at)),
            *((v.label, v.value) for v in trail.versions)]
    if trail.number is not None:
        rows += [(say("Number of the record", "Nummer der Aufzeichnung"), str(trail.number)), (say("Checksum, SHA-256", "Prüfsumme, SHA-256"), trail.checksum),
                 (say("Checksum of the record before", "Prüfsumme der Aufzeichnung davor"), trail.previous or "—")]
    return rows


def remark(trail: AuditTrail, *, changed: bool = False, missing: bool = False) -> str | None:
    """What a reader has to know before relying on this trail; None when it is as it was stored."""
    say = _words(trail)
    if changed:
        return say("This record was changed after it was stored. Do not rely on it.", "Diese Aufzeichnung wurde nach dem Speichern verändert. Verlassen Sie sich nicht darauf.")
    if missing:
        return say("The audit trail of this answer is missing. ARP stored audit trails at that time, so it was deleted or could not be stored. "
                   "The steps are built from the answer itself, without the values behind the figures.",
                   "Der Audit Trail dieser Antwort fehlt. ARP speicherte damals schon Audit Trails, er wurde also gelöscht oder konnte nicht gespeichert werden. "
                   "Die Schritte sind aus der Antwort selbst gebaut, ohne die Werte hinter den Zahlen.")
    return None if trail.complete else say(
        "This answer is from before ARP stored audit trails. The steps are built from the answer itself, without the values behind the figures.",
        "Diese Antwort stammt aus der Zeit, bevor ARP Audit Trails speicherte. Die Schritte sind aus der Antwort selbst gebaut, ohne die Werte hinter den Zahlen.")


def _verdict(agrees: bool | None, say: Words) -> str:
    return say("not checked, rows were cut", "nicht geprüft, Zeilen gekürzt") if agrees is None else say("yes", "ja") if agrees else say("NO", "NEIN")


def _whole(value: float | None) -> float | None:
    """A count as a whole number: 161, not 161.00."""
    return int(value) if value is not None and float(value).is_integer() else value


def _figure_rows(table: AuditTable, say: Words) -> list[list[Any]]:
    head = [say("Figure", "Zahl"), say("Shown", "Gezeigt"), say("Calculated again", "Nachgerechnet"), say("How", "Rechnung"), say("Agrees", "Stimmt")]
    return [head, *([f.label, _whole(f.shown), _whole(f.again), f.how, _verdict(f.agrees, say)] for f in table.figures)]


def _step_blocks(n: int, step: AuditStep, say: Words, most: int) -> Iterator[Block]:
    failed = f" ({say('failed', 'fehlgeschlagen')})" if step.status == "failed" else ""
    yield "heading", f"{n}. {step.title}{failed}"
    ran = [say.pair(BY[step.by]), _time(step.at), f"{step.seconds:g} s" if step.seconds is not None else ""]
    yield "note", " · ".join(part for part in ran if part)
    if step.text:
        yield "text", step.text
    if step.inputs:
        yield "table", [[say("Input", "Eingabe"), say("Value", "Wert")], *([e.label, e.value] for e in step.inputs)]
    if step.code:
        yield "code", step.code
    for table in step.tables:
        if table.figures:
            yield from _cut(_figure_rows(table, say), [f.agrees is not False for f in table.figures], 2 * most, say)
        if table.rows:
            yield "text", f"{table.title}:"
            yield "table", _paper_columns(table, most)
        if table.total_rows > most:
            yield "note", say(f"The first {most} of {table.total_rows} rows. The Excel file has all.", f"Die ersten {most} von {table.total_rows} Zeilen. Die Excel-Datei hat alle.")
    for note in step.notes:
        yield "note", note


def _cut(rows: list[list[Any]], fine: list[bool], most: int, say: Words) -> Iterator[Block]:
    """A table with its first rows; one that needs a look (`fine` is False) is never left out."""
    head, *body = rows
    kept = [row for i, (row, ok) in enumerate(zip(body, fine, strict=True)) if i < most or not ok]
    yield "table", [head, *kept]
    if len(kept) < len(body):
        yield "note", say(f"{len(kept)} of {len(body)} rows. The Excel file has all.", f"{len(kept)} von {len(body)} Zeilen. Die Excel-Datei hat alle.")


def _paper_columns(table: AuditTable, most: int) -> list[list[Any]]:
    """The first rows of the values. Of a wide table only the columns that differ from row to row or that a figure is made of."""
    rows = [table.columns, *table.rows[:most]]
    if len(table.columns) <= 10:
        return rows
    used = {i for f in table.figures for i in (f.numerator, f.denominator, f.where_column)} | {i for f in table.formulas for i in (f.result, f.a, f.b)}
    kept = [i for i in range(len(table.columns)) if i in used or len({str(row[i]) for row in table.rows}) > 1]
    return [[row[i] for i in kept] for row in rows]


def _answer_blocks(answer: str) -> Iterator[Block]:
    for part in markdown_tables(answer):
        if isinstance(part, list):
            yield "table", part
        else:
            yield from (("text", line.lstrip("# ")) for line in part.splitlines() if line.strip())


def blocks(trail: AuditTrail, note: str | None = None, most: int = PAPER_ROWS) -> Iterator[Block]:
    """The trail in reading order for every format on paper."""
    say = _words(trail)
    yield "table", [[say("About this answer", "Zu dieser Antwort"), ""], *map(list, _about(trail, say))]
    if note:
        yield "note", note
    for n, step in enumerate(trail.steps, 1):
        yield from _step_blocks(n, step, say, most)
    if trail.answer:
        yield "heading", say("The answer", "Die Antwort")
        yield from _answer_blocks(trail.answer)
    if trail.numbers:
        yield "heading", say("Where each number stands", "Wo jede Zahl steht")
        yield from _cut(_number_rows(trail, say), [n.found is not None for n in trail.numbers], 2 * most, say)


def _number_rows(trail: AuditTrail, say: Words) -> list[list[Any]]:
    return [[say("Number", "Zahl"), say("Found at", "Gefunden bei"), say("Sentence", "Satz")],
            *([n.number, n.found or say("not matched, please look", "nicht zugeordnet, bitte ansehen"), n.sentence] for n in trail.numbers)]


def _title(trail: AuditTrail) -> str:
    return f"Audit Trail: {trail.question}"


def _texts(rows: list[list[Any]]) -> list[list[str]]:
    return [["" if v is None else v if isinstance(v, str) else format_value("", v) for v in row] for row in rows]


def _on_page(rows: list[list[Any]]) -> list[list[str]]:
    """The cells of a table on an A4 page, a long text cut."""
    return [[c if len(c) <= _PAGE_CELL else c[:_PAGE_CELL].rsplit(" ", 1)[0] + " …" for c in row] for row in _texts(rows)]


def as_markdown(trail: AuditTrail, note: str | None = None) -> str:
    def cell(text: str) -> str:
        return text.replace("|", "\\|").replace("\n", " ")

    out = [f"# {_title(trail)}"]
    for kind, body in blocks(trail, note):
        if kind == "table":
            head, *rows = [[cell(c) for c in row] for row in _texts(body)]
            out.append("\n".join(f"| {' | '.join(row)} |" for row in (head, ["---"] * len(head), *rows)))
        else:
            out.append({"heading": f"## {body}", "note": f"_{body}_", "code": f"```python\n{body}\n```"}.get(kind, body))
    return "\n\n".join(out) + "\n"


def as_text(trail: AuditTrail, note: str | None = None) -> str:
    out = [_title(trail)]
    for kind, body in blocks(trail, note):
        if kind == "heading":
            out.append(f"\n{body}\n{'-' * len(body)}")
        elif kind == "table":
            head, *rows = _texts(body)
            lines = [f"  {row[0]}: {row[1]}" for row in rows] if len(head) == 2 else ["  " + "; ".join(f"{h}: {c}" for h, c in zip(head, row, strict=True) if c) for row in rows]
            out.append("\n".join(lines))
        else:
            out.append(body.replace("**", ""))
    return "\n".join(out) + "\n"


def as_html(trail: AuditTrail, note: str | None = None) -> str:
    out = [f"<h1>{html.escape(_title(trail))}</h1>"]
    for kind, body in blocks(trail, note, _PAGE_ROWS):
        if kind == "table":
            out.append(cells_html(_on_page(body), html.escape))
        else:
            tag = {"heading": "h2", "note": "p", "code": "pre"}.get(kind, "p")
            css = ' class="note"' if kind == "note" else ""
            out += [f"<{tag}{css}>{html.escape(part)}</{tag}>" for part in (body.replace("**", "").split("\n\n") if kind == "text" else [body])]
    return page_html("<style>@page { size: A4 landscape; margin: 14mm; }</style>" + "".join(out))


def as_docx(trail: AuditTrail, note: str | None = None) -> bytes:
    from docx.enum.section import WD_ORIENT
    from docx.shared import Mm, Pt, RGBColor

    from arp.agent.export_docx import add_cells, add_heading, new_document
    from arp.agent.file_style import INK, INK_2, rgb

    doc = new_document()
    page = doc.sections[0]
    page.orientation, page.page_width, page.page_height = WD_ORIENT.LANDSCAPE, Mm(297), Mm(210)

    def line(text: str, size: float, color: str = INK, font: str | None = None, *, bold: bool = False) -> None:
        place = doc.add_paragraph()
        place.paragraph_format.space_after = Pt(4)
        run = place.add_run(text)
        run.bold, run.font.size, run.font.color.rgb = bold, Pt(size), RGBColor.from_string(rgb(color))
        if font:
            run.font.name = font

    line(_title(trail), 18, bold=True)
    for kind, body in blocks(trail, note, _PAGE_ROWS):
        if kind == "table":
            add_cells(doc, _on_page(body), _LANDSCAPE)
            doc.add_paragraph().paragraph_format.space_after = Pt(0)  # Word joins two tables without a line between them
        elif kind == "heading":
            add_heading(doc, body)
        elif kind == "code":
            line(body, 8, font="Consolas")
        else:
            for part in body.replace("**", "").split("\n\n"):
                line(part, 8.5 if kind == "note" else 10, INK_2 if kind == "note" else INK)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# --- Excel -----------------------------------------------------------------------------------------------------


def _criterion(value: str) -> str:
    """The text of a SUMIFS or COUNTIFS condition that matches exactly this value."""
    safe = "".join(f"~{c}" if c in "~*?" else c for c in value)
    return '"="' if value == "" else '"=' + safe.replace('"', '""') + '"'


def _formula(figure: AuditFigure, sheet: str, rows: int) -> str:
    """The figure as Excel calculates it from the sheet with its values."""
    def cells(i: int) -> str:
        letter = get_column_letter(i + 1)
        return f"'{sheet}'!${letter}$2:${letter}${rows + 1}"

    if figure.expression:
        letter = get_column_letter(figure.numerator + 1)
        return "=" + re.sub(r"\{(\d+)\}", lambda m: f"'{sheet}'!${letter}${int(m[1]) + 2}", figure.expression)
    where = None if figure.where_column is None else (cells(figure.where_column), _criterion(figure.where_value or ""))
    if figure.numerator is None:
        return f"=COUNTIFS({where[0]},{where[1]})" if where else f"=ROWS({cells(0)})"
    if figure.median:
        values = cells(figure.numerator)
        return f"=MEDIAN({values})" if where is None else f"=MEDIAN(IF(({where[0]}={_quoted(figure.where_value or '')})*ISNUMBER({values}),{values}))"

    def total(i: int) -> str:
        return f"SUMIFS({cells(i)},{where[0]},{where[1]})" if where else f"SUM({cells(i)})"

    below = total(figure.denominator) if figure.denominator is not None else None if figure.divisor is None else repr(figure.divisor)
    return "=" + total(figure.numerator) + (f"/{below}" if below else "") + (f"*{figure.factor!r}" if figure.factor != 1 else "")


def _quoted(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _row_formula(kind: str, a: str, b: str) -> str:
    worked = {"share": f"{a}/{b}*100", "ratio": f"{a}/{b}", "product": f"{a}*{b}", "growth": f"({a}/{b}-1)*100"}[kind]
    empty = f'OR({a}="",{b}="")' if kind == "product" else f'OR({a}="",{b}="",{b}=0)'
    return f'=IF({empty},"",{worked})'


def _live(ws, row: int, column: int, formula: str, *, array: bool = False, whole: bool = False) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    cell = ws.cell(row=row, column=column)
    cell.value = ArrayFormula(cell.coordinate, formula) if array else formula
    cell.number_format, cell.font = "#,##0" if whole else "#,##0.00", Font(name=OFFICE_FONT, size=10)


def _values_sheet(sheet: Callable[..., Any], n: int, table: AuditTable, say: Words):
    """The values of a table; a column that was calculated row by row stands again at the right as a formula."""
    again = [f"{table.columns[f.result]}, {say('calculated again', 'nachgerechnet')}" for f in table.formulas]
    ws = sheet(f"{n} {table.title}", [*table.columns, *again], [[*row, *([None] * len(again))] for row in table.rows])
    for k, formula in enumerate(table.formulas):
        for r in range(2, len(table.rows) + 2):
            _live(ws, r, len(table.columns) + k + 1, _row_formula(formula.kind, f"{get_column_letter(formula.a + 1)}{r}", f"{get_column_letter(formula.b + 1)}{r}"))
    return ws


def as_xlsx(trail: AuditTrail, note: str | None = None) -> bytes:
    """Sheet 1 says what was asked and done, then come the figures as formulas, the numbers of the text, and a sheet per table of values."""
    say, wb = _words(trail), Workbook()
    wb.remove(wb.active)

    def sheet(title: str, columns: list[str], rows: list[list[Any]]):
        return add_sheet(wb, title, columns, rows)

    sheet("Audit Trail", [say("About this answer", "Zu dieser Antwort"), ""], [*map(list, _about(trail, say)), *([[say("Note", "Hinweis"), note]] if note else []),
                                                                             *([[say("Answer", "Antwort"), trail.answer.replace("**", "")]] if trail.answer else [])])
    sheet(say("Steps", "Schritte"), [say("No.", "Nr."), say("Step", "Schritt"), say("Worked by", "Wer"), say("Started", "Beginn"), say("Seconds", "Sekunden"),
                                     say("What was done", "Was gemacht wurde"), say("Inputs", "Eingaben"), say("Notes", "Hinweise"), say("State", "Stand")],
          [[n, s.title, say.pair(BY[s.by]), _time(s.at), s.seconds, s.text, "\n".join(f"{e.label}: {e.value}" for e in s.inputs), "\n".join(s.notes),
            say("done", "fertig") if s.status == "done" else say("failed", "fehlgeschlagen")] for n, s in enumerate(trail.steps, 1)])
    tables = [(n, t) for n, s in enumerate(trail.steps, 1) for t in s.tables if t.columns]
    figures = [(n, t, f) for n, t in tables for f in t.figures]
    checks = sheet(say("Figures", "Zahlen"), [say("Step", "Schritt"), say("Figure", "Zahl"), say("Shown", "Gezeigt"), say("Calculated again by ARP", "Von ARP nachgerechnet"),
                                             say("Excel formula", "Excel-Formel"), say("Agrees", "Stimmt"), say("How", "Rechnung")],
                   [[n, f.label, _whole(f.shown), _whole(f.again), None, None, f.how] for n, t, f in figures]) if figures else None
    if trail.numbers:
        sheet(say("Numbers of the text", "Zahlen des Textes"), *(lambda rows: (rows[0], rows[1:]))(_number_rows(trail, say)))
    for n, step in enumerate(trail.steps, 1):
        if step.code:
            ws = sheet(f"{n} {say('Code', 'Code')}", ["Python"], [[line] for line in step.code.splitlines()])
            ws.column_dimensions["A"].width = 120
            for cell in ws["A"][1:]:
                cell.font, cell.alignment = Font(name="Consolas", size=9), Alignment(wrap_text=False)
    names = {id(t): _values_sheet(sheet, n, t, say).title for n, t in tables}
    for r, (_, table, figure) in enumerate(figures, 2):
        if figure.agrees is None or not table.rows:
            checks.cell(row=r, column=6, value=_verdict(None, say))
            continue
        _live(checks, r, 5, _formula(figure, names[id(table)], len(table.rows)), array=figure.median and figure.where_column is not None,
              whole=isinstance(_whole(figure.shown), int))
        yes, no = say("yes", "ja"), say("NO", "NEIN")
        _live(checks, r, 6, f'=IF(ABS(E{r}-C{r})<=0.005+ABS(C{r})*0.000000001,"{yes}","{no}")' if figure.shown is not None else f'="{yes}"')
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def as_pdf(trail: AuditTrail, note: str | None = None) -> bytes:
    from arp.reporting import browser  # reporting extra, imported when a PDF is asked for

    return browser.print_a4_pdf(as_html(trail, note))


MAKE: dict[str, tuple[Callable[[AuditTrail, str | None], bytes], str]] = {
    "xlsx": (as_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "docx": (as_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "pdf": (as_pdf, "application/pdf"),
    "md": (lambda t, note: as_markdown(t, note).encode(), "text/markdown; charset=utf-8"),
    "txt": (lambda t, note: as_text(t, note).encode(), "text/plain; charset=utf-8"),
    "json": (lambda t, _: t.model_dump_json(indent=2, exclude_unset=True).encode(), "application/json"),
}
