"""The Word file of a standard report (spec fast-rfp-and-reports, slice 3): the blocks as title, headings, paragraphs and
plain tables. Numbers are shown as their text; the release check reads that text back."""

from __future__ import annotations

import io

from docx import Document

from arp.reporting.standard.blocks import blocks, clean, grid, shown
from arp.reporting.standard.content import ReportContent


def render(content: ReportContent) -> bytes:
    doc = Document()
    for block in blocks(content):
        if block.kind == "title":
            doc.add_heading(clean(block.text), level=0)
        elif block.kind == "heading":
            doc.add_heading(clean(block.text), level=1)
        elif block.kind == "text":
            doc.add_paragraph(clean(block.text))
        else:
            rows = grid(block.table)
            table = doc.add_table(rows=len(rows), cols=len(rows[0]), style="Table Grid")
            for r, values in enumerate(rows):
                for c, value in enumerate(values):
                    cell = table.cell(r, c)
                    cell.text = clean(shown(value))
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            doc.add_paragraph("")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
