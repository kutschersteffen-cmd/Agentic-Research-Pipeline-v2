"""The slides of the UK Stewardship Code report as PowerPoint (spec `uk-stewardship-report`, slice 5), in the house layout."""

from __future__ import annotations

import io
import tempfile
from copy import deepcopy
from pathlib import Path

from arp.reporting.house_pptx import build_house_pptx
from arp.reporting.standard.content import GAP
from arp.reporting.standard.deck import ROWS_PER_SLIDE, _fit, _text, _widths
from arp.reporting.standard.engagement_report import _cell
from arp.schemas.reporting import ColumnKind, DatasetColumn, Deck, QuantitativeDataset, SlideContent, TableSpec

_NO_HEADER = ("", "")


def slides_pptx(slides, pictures: dict, footer: str) -> bytes:
    """`slides` are the `ReportSlide`s of the desk and `pictures` those of their charts by id. The first slide is the title."""
    from pptx import Presentation

    with tempfile.TemporaryDirectory(prefix="arp_slides_") as tmp:
        deck, tables, headers = Deck(title=slides[0].title, slides=[]), [], {}
        for n, slide in enumerate(slides):
            picture = pictures[slide.charts[0]] if slide.charts else None
            layout: dict = {"layout": "bullets", "variant": "five", "slots": {"items": [_text(line) for line in slide.lines]}}
            if n == 0:
                layout = {"layout": "title", "variant": "plain", "slots": {"title": _text(slide.title), "subtitle": _text(" ".join(slide.lines))}}
            elif picture and picture.png:
                (path := Path(tmp) / f"{n}.png").write_bytes(picture.image[0])
                layout = {"layout": "image", "variant": "default", "image_path": str(path), "slots": {"caption": " "}}
            elif picture or slide.figures:
                columns, rows = (picture.columns, picture.rows) if picture else (_NO_HEADER, [(f.name, f.value) for f in slide.figures])
                table, headers[n] = _table(f"t{n}", tuple(map(_text, columns)), rows)
                tables.append(table)
                most = ROWS_PER_SLIDE if len(rows) <= ROWS_PER_SLIDE else ROWS_PER_SLIDE - 1  # one row for the words on the others
                layout = {"layout": "table", "variant": "compact", "table": TableSpec(dataset_id=table.dataset_id, max_rows=most)}
            deck.slides.append(SlideContent(headline=_text(slide.title), source_refs=[footer] if footer else [], **layout))
        prs = Presentation(str(build_house_pptx(deck, tables, Path(tmp) / "slides.pptx")))
    for n, (slide, made) in enumerate(zip(slides, prs.slides, strict=True)):
        if n in headers:
            _header(next(s for s in made.shapes if s.has_table), *headers[n])
        elif slide.charts:
            about = pictures[slide.charts[0]].subtitle
            _paragraphs(next(s for s in made.shapes if s.name == "slot:caption"), [_text(line) for line in (*slide.lines, about) if line] or [""])
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _table(name: str, columns: tuple[str, ...], rows) -> tuple[QuantitativeDataset, tuple]:
    """The table under names that differ, and its header as written with the share of each column."""
    fitted, shares = _fit(columns, [tuple(GAP if v in (None, "") else _text(_cell(v)) for v in row) for row in rows])
    keys = [f"c{i}" for i in range(len(columns))]
    data = QuantitativeDataset(dataset_id=name, name=name, columns=[DatasetColumn(name=k, kind=ColumnKind.CATEGORY) for k in keys], rows=[dict(zip(keys, r, strict=True)) for r in fitted])
    return data, (columns, shares)


def _header(shape, columns: tuple[str, ...], shares: tuple[float, ...]) -> None:
    for cell, name in zip(shape.table.rows[0].cells, columns, strict=True):
        cell.text_frame.paragraphs[0].runs[0].text = name
    _widths(shape, shares)


def _paragraphs(shape, lines: list[str]) -> None:
    """Each line as a paragraph that looks like the one there is."""
    first = shape.text_frame.paragraphs[0]
    first.space_after = first.runs[0].font.size
    for _ in lines[1:]:
        first._p.addnext(deepcopy(first._p))
    for paragraph, line in zip(shape.text_frame.paragraphs, lines, strict=True):
        paragraph.runs[0].text = line
