"""One case study per 16:9 slide (spec engagement-case-studies, slice 2): a header band, reason, goal and next step on the left,
timeline, result and before and after on the right. A collection adds a cover and contents slides.
Every slot is a text box named `slot:<name>`; the release check reads them back and estimates whether the text fits."""

from __future__ import annotations

import io
from datetime import UTC, datetime

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt

from arp.reporting.house_style import load_tokens
from arp.reporting.standard.one_page import BODY, CONTENTS_PER_PAGE, SMALL, Sheet, height_of, lines_of, slot_paragraphs

W, H = 960.0, 540.0  # points: a 13.33 x 7.5 inch slide
VALUE = 14.0
# slot -> (x, y, width, height) in points
SLOTS = {
    "reason": (28, 66, 440, 176), "goal": (28, 246, 440, 176), "next_step": (28, 426, 440, 92),
    "timeline": (492, 66, 440, 156), "result": (492, 226, 440, 174),
}  # fmt: skip
FIGURE_BOXES = ((492, 404, 140, 112), (642, 404, 140, 112), (792, 404, 140, 112))
TITLE_BOX, SUBTITLE_BOX, CLOSING_BOX = (28, 8, 904, 30), (28, 40, 904, 16), (28, 520, 904, 18)


def _family(stack: str) -> str:
    return stack.split(",")[0].strip().strip("'\"")


def _rgb(color: str) -> RGBColor:
    return RGBColor.from_string(color.lstrip("#"))


def _text(slide, name: str, box, paragraphs: list[tuple[str, float, bool, str]], font: str) -> None:
    shape = slide.shapes.add_textbox(*(Pt(v) for v in box))
    shape.name = name
    frame = shape.text_frame
    frame.word_wrap, frame.vertical_anchor = True, MSO_ANCHOR.TOP
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    for i, (text, size, bold, color) in enumerate(paragraphs):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.alignment, para.space_after = PP_ALIGN.LEFT, Pt(3)
        run = para.add_run()
        run.text = text
        run.font.name, run.font.size, run.font.bold, run.font.color.rgb = font, Pt(size), bold, _rgb(color)


def _band(slide, color: str) -> None:
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Pt(W), Pt(60))
    shape.name = "band"
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(color)
    shape.line.fill.background()


def _header(slide, sheet: Sheet, font: str) -> None:
    _text(slide, "slot:title", TITLE_BOX, [(sheet.title, 22, True, "#ffffff")], font)
    _text(slide, "slot:subtitle", SUBTITLE_BOX, [(sheet.subtitle, 11, False, "#ffffff")], font)


def too_large(sheet: Sheet) -> list[str]:
    """The slots whose text needs more room than the slot has, estimated."""
    out = []
    if sheet.kind != "case":
        return ["lines"] if len(sheet.lines) > CONTENTS_PER_PAGE else []
    slots = slot_paragraphs(sheet)
    out += [n for n, (_, _, w, h) in SLOTS.items() if height_of(slots[n], w, BODY) > h]
    out += ["title"] if lines_of(sheet.title, TITLE_BOX[2], 22) > 1 else []
    out += ["subtitle"] if lines_of(sheet.subtitle, SUBTITLE_BOX[2], 11) > 1 else []
    out += ["closing"] if lines_of(sheet.closing, CLOSING_BOX[2], SMALL) > 1 else []
    for (label, year, value, source), (_, _, w, h) in zip(sheet.boxes(), FIGURE_BOXES, strict=False):
        if (
            height_of([f"{label} {year}".strip()], w, SMALL)
            + height_of([value], w, VALUE)
            + height_of([source] if source else [], w, SMALL)
            > h
        ):
            out.append(label.lower())
    return out


def _case(slide, sheet: Sheet, font: str, c) -> None:
    for name, paragraphs in slot_paragraphs(sheet).items():
        heading, *rest = paragraphs
        _text(
            slide, f"slot:{name}", SLOTS[name], [(heading, BODY, True, c.accent), *((p, BODY, False, c.ink) for p in rest)], font
        )
    for box, (label, year, value, source) in zip(FIGURE_BOXES, sheet.boxes(), strict=False):
        shown = [(f"{label} {year}".strip(), SMALL, True, c.ink_muted), (value, VALUE, True, c.ink)]
        shown += [(source, SMALL, False, c.ink_muted)] if source else []
        _text(slide, f"slot:{label.lower()}", box, shown, font)
    _text(slide, "slot:closing", CLOSING_BOX, [(sheet.closing, SMALL, False, c.ink_muted)], font)


def _listing(slide, sheet: Sheet, font: str, c) -> None:
    half = (len(sheet.lines) + 1) // 2  # two columns
    for name, x, lines in (("lines", 28, sheet.lines[:half]), ("more_lines", 492, sheet.lines[half:])):
        _text(slide, f"slot:{name}", (x, 90, 440, 420), [(line, 12, False, c.ink) for line in lines], font)


def render(sheets: list[Sheet], title: str, author: str = "ARP") -> bytes:
    tokens = load_tokens()
    c, font = tokens.colors("light"), _family(tokens.fonts.body)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(W), Pt(H)
    for sheet in sheets:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _band(slide, c.ink)
        _header(slide, sheet, font)
        (_case if sheet.kind == "case" else _listing)(slide, sheet, font, c)
    props, now = prs.core_properties, datetime.now(UTC)
    props.title, props.author, props.last_modified_by, props.created, props.modified = title, author, author, now, now
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
