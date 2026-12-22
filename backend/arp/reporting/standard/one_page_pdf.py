"""One case study per A4 page as a PDF (spec engagement-case-studies, slice 2): HTML in the house colours, printed by the
browser. Every slot has a fixed height, so a text that does not fit is found by measuring (`overflowing`) and never shown cut."""

from __future__ import annotations

from html import escape

from arp.reporting.browser import overflowing_slots, print_a4_pdf
from arp.reporting.house_style import load_tokens
from arp.reporting.standard.one_page import Sheet, slot_paragraphs

CSS = """
@page { size: A4; margin: 0 }
* { box-sizing: border-box; text-transform: none }
body { margin: 0; font-family: %(font)s; color: %(ink)s; font-size: 9.5pt; line-height: 1.3 }
.page { width: 210mm; height: 297mm; padding: 12mm; page-break-after: always; position: relative; overflow: hidden }
.page:last-child { page-break-after: auto }
.head { background: %(ink)s; color: #fff; padding: 4mm 5mm; height: 24mm }
.head h1 { margin: 0; font-size: 18pt } .head p { margin: 1mm 0 0; font-size: 10pt }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 6mm; margin-top: 4mm }
.slot { overflow: hidden; overflow-wrap: anywhere } .slot h2 { margin: 0 0 1mm; font-size: 9.5pt; color: %(accent)s } .slot p { margin: 0 0 1mm }
.row { display: grid; grid-template-columns: 22mm 1fr; gap: 2mm; margin: 0 0 1mm }
.figure { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6mm; margin-top: 4mm; height: 32mm }
.figure .slot small { color: %(muted)s; font-size: 9pt; display: block } .figure .slot b { font-size: 18pt; display: block }
.closing { position: absolute; left: 12mm; right: 12mm; bottom: 8mm; color: %(muted)s; font-size: 9pt }
.list p { font-size: 12pt; margin: 0 0 2mm }
"""
HEIGHTS = {"reason": 68, "goal": 68, "next_step": 38, "timeline": 100, "result": 76}  # mm


def _slot(name: str, paragraphs: list[str], height: float) -> str:
    heading, *rest = paragraphs
    if name == "timeline":
        body = "".join(f'<div class="row"><b>{escape(d)}</b><span>{escape(t)}</span></div>' for d, t in _rows(rest))
    else:
        body = "".join(f"<p>{escape(p)}</p>" for p in rest)
    return f'<div class="slot" data-slot="{name}" style="height:{height}mm"><h2>{escape(heading)}</h2>{body}</div>'


def _rows(entries: list[str]) -> list[tuple[str, str]]:
    return [(e[:10], e[12:]) if len(e) > 12 and e[10:12] == "  " else ("", e) for e in entries]


def _figure(sheet: Sheet) -> str:
    cells = [
        ("Before", *sheet.figure[0]) if sheet.figure else None,
        ("After", *sheet.figure[1]) if len(sheet.figure) > 1 else None,
    ]
    cells.append(("Change", "", sheet.change, "") if sheet.change else None)
    out = []
    for cell in cells:
        if cell is None:
            out.append("<div></div>")
            continue
        label, year, value, source = cell
        out.append(
            f'<div class="slot" data-slot="{label.lower()}"><small>{escape((label + " " + year).strip())}</small><b>{escape(value)}</b>'
            f"<small>{escape(source)}</small></div>"
        )
    return f'<div class="figure">{"".join(out)}</div>'


def _page(sheet: Sheet) -> str:
    head = f'<div class="head"><h1>{escape(sheet.title)}</h1><p>{escape(sheet.subtitle)}</p></div>'
    if sheet.kind != "case":
        lines = "".join(f"<p>{escape(line)}</p>" for line in sheet.lines)
        return f'<div class="page">{head}<div class="list" style="margin-top:6mm">{lines}</div></div>'
    slots = slot_paragraphs(sheet)

    def column(names: tuple[str, ...]) -> str:
        return "".join(_slot(n, slots[n], HEIGHTS[n]) for n in names)

    return (
        f'<div class="page">{head}<div class="cols"><div>{column(("reason", "goal", "next_step"))}</div>'
        f'<div>{column(("timeline", "result"))}</div></div>{_figure(sheet)}<div class="closing">{escape(sheet.closing)}</div></div>'
    )


def html(sheets: list[Sheet]) -> str:
    c, tokens = load_tokens().colors("light"), load_tokens()
    css = CSS % {"font": tokens.fonts.body, "ink": c.ink, "muted": c.ink_muted, "accent": c.accent}
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(_page(s) for s in sheets)}</body></html>"


def render(sheets: list[Sheet], title: str, author: str = "ARP") -> bytes:
    """Call from a worker thread: it runs its own event loop."""
    import io

    import pymupdf

    data = print_a4_pdf(html(sheets))
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        pdf.set_metadata({"title": title, "author": author})
        out = io.BytesIO()
        pdf.save(out)
    return out.getvalue()


def overflow(sheets: list[Sheet]) -> list[str]:
    """The slots whose text does not fit, by name."""
    return overflowing_slots(html(sheets))
