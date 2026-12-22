"""The chart of a standard report as SVG text (spec fast-rfp-and-reports, slice 3): bars, columns or a line with the value
of every point written at it in the format of its `Num`. A gap has no mark and no label. Used for the PDF; PowerPoint
gets a native chart."""

from __future__ import annotations

import textwrap
from html import escape

from arp.reporting.standard.content import Chart, display

_SIZE = 28  # px on the 1920 px canvas
_TOP, _BOTTOM = 60, 70


def _scale(values: list[float | None]) -> tuple[float, float]:
    present = [v for v in values if v is not None]
    return min([0, *present]), max([0, *present]) or 1


def _text(x: float, y: float, text: str, anchor: str = "middle") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{_SIZE}" fill="currentColor">{escape(text)}</text>'


def _columns(chart: Chart, w: float, h: float, color: str) -> list[str]:
    s, n = chart.series[0], len(chart.categories)
    lo, hi = _scale([v.value if v else None for v in s.values])
    plot = h - _TOP - _BOTTOM
    base = _TOP + hi / (hi - lo) * plot
    step = (w - 80) / n
    out = []
    for i, (cat, v) in enumerate(zip(chart.categories, s.values, strict=True)):
        cx = 40 + step * (i + 0.5)
        out.append(_text(cx, h - 24, cat))
        if v is None:
            continue
        top = base - v.value / (hi - lo) * plot
        out.append(f'<rect x="{cx - step * 0.3:.1f}" y="{min(top, base):.1f}" width="{step * 0.6:.1f}" height="{abs(base - top):.1f}" fill="{color}"/>')
        out.append(_text(cx, (top - 12) if v.value >= 0 else top + _SIZE + 8, display(v)))
    return out


_CAPITAL_PX = 20  # the widest character of the 28 px label font
_LABEL_MAX = 600


def _label(text: str, room: float, two_lines: bool) -> list[str]:
    """The category text in lines that fit `room` px: two where the bars leave the height, else one cut with an ellipsis."""
    width = max(int(room // _CAPITAL_PX), 4)
    lines = textwrap.wrap(text, width) or [text]
    if len(lines) <= (2 if two_lines else 1):
        return lines
    keep = lines[: 2 if two_lines else 1]
    keep[-1] = keep[-1][: width - 1] + "…"
    return keep


def _rows(chart: Chart, w: float, h: float, color: str) -> list[str]:
    s, n = chart.series[0], len(chart.categories)
    left = min(_LABEL_MAX, _CAPITAL_PX * max(len(c) for c in chart.categories) + 40)
    lo, hi = _scale([v.value if v else None for v in s.values])
    room = w - left - 220
    base = left + (-lo) / (hi - lo) * room
    step = (h - 20) / n
    out = []
    for i, (cat, v) in enumerate(zip(chart.categories, s.values, strict=True)):
        cy = 10 + step * (i + 0.5)
        lines = _label(cat, left - 24, step >= 2 * _SIZE + 8)
        out += [_text(left - 14, cy + _SIZE / 3 + (j - (len(lines) - 1) / 2) * (_SIZE + 2), line, "end") for j, line in enumerate(lines)]
        if v is None:
            continue
        end = base + v.value / (hi - lo) * room
        out.append(f'<rect x="{min(base, end):.1f}" y="{cy - step * 0.3:.1f}" width="{abs(end - base):.1f}" height="{step * 0.6:.1f}" fill="{color}"/>')
        out.append(_text(max(base, end) + 12, cy + _SIZE / 3, display(v), "start"))
    return out


def _line(chart: Chart, w: float, h: float, color: str) -> list[str]:
    s, n = chart.series[0], len(chart.categories)
    lo, hi = _scale([v.value if v else None for v in s.values])
    plot, step = h - _TOP - _BOTTOM, (w - 80) / n
    out, run = [], []

    def flush() -> None:
        if len(run) > 1:
            out.append(f'<polyline fill="none" stroke="{color}" stroke-width="5" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in run)}"/>')
        run.clear()

    for i, (cat, v) in enumerate(zip(chart.categories, s.values, strict=True)):
        cx = 40 + step * (i + 0.5)
        out.append(_text(cx, h - 24, cat))
        if v is None:
            flush()
            continue
        cy = _TOP + (hi - v.value) / (hi - lo) * plot
        run.append((cx, cy))
        out += [f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="8" fill="{color}"/>', _text(cx, cy - 18, display(v))]
    flush()
    return out


_DRAW = {"column": _columns, "bar": _rows, "line": _line}


def chart_svg(chart: Chart, w: float, h: float, color: str) -> str:
    body = "".join(_DRAW[chart.kind](chart, w, h, color))
    return f'<svg xmlns="http://www.w3.org/2000/svg" class="marks" viewBox="0 0 {w:g} {h:g}" width="{w:g}" height="{h:g}">{body}</svg>'
