"""The charts of a written answer (`result["report"]["charts"]`, see `vote_answer.report`) for its files: a picture for
Word and PDF, a native chart that can be edited for Excel and PowerPoint. Every chart stands under the heading of the
narrative that has its name, with the same figures as a table below it.

A chart is `{"heading", "kind": "bar" | "column", "columns": [label, ...], "rows": [[label, number, ...]], "plotted": [i, j]}`;
`plotted` are the columns that are drawn."""
from __future__ import annotations

from typing import Any

_WIDTH = 1200  # px; the labels of 24 px are 10 pt high on a page


def charts_of(result: Any) -> dict[str, dict[str, Any]]:
    """Heading -> chart."""
    report = result.get("report") if isinstance(result, dict) else None
    return {c["heading"]: c for c in (report or {}).get("charts") or []}


def _colors() -> list[str]:
    from arp.reporting.house_style import load_tokens

    house = load_tokens().graphite
    return [house["series_2"], house["highlight"]]


def legend(chart: dict[str, Any]) -> list[tuple[str, str]]:
    """`(name, "#rrggbb")` of every series."""
    return list(zip((chart["columns"][i] for i in chart["plotted"]), _colors(), strict=False))


def _spec(chart: dict[str, Any], tokens) -> dict:
    from arp.reporting.primitives import ChartPrim, Series
    from arp.reporting.vega import chart_spec

    rows = chart["rows"]
    height = 24 + 76 * len(rows) if chart["kind"] == "bar" else 380
    series = [Series(name, [row[i] for row in rows], [color] * len(rows)) for i, (name, color) in zip(chart["plotted"], legend(chart), strict=True)]
    return chart_spec(ChartPrim("chart", 0, 0, _WIDTH, height, chart["kind"], [row[0] for row in rows], series, "", True), tokens, "light", highlight=False)


def picture(chart: dict[str, Any]) -> bytes | None:
    """The chart as PNG; None without the reporting extra, the table below it has the figures."""
    from arp.reporting.house_style import load_tokens

    try:
        from arp.reporting.vega import to_png

        tokens = load_tokens()
        return to_png(_spec(chart, tokens), tokens)
    except ImportError:
        return None


def add_to_sheet(ws, chart: dict[str, Any]) -> None:
    """A native Excel chart beside the table in A1 of `ws`."""
    from openpyxl.chart import BarChart, Reference

    drawn, last = BarChart(), len(chart["rows"]) + 1
    drawn.type = "bar" if chart["kind"] == "bar" else "col"
    drawn.title, drawn.height, drawn.width = chart["heading"], max(7.5, 1.4 * last), 18
    for i, (_, color) in zip(chart["plotted"], legend(chart), strict=True):
        drawn.add_data(Reference(ws, min_col=i + 1, min_row=1, max_row=last), titles_from_data=True)
        drawn.series[-1].graphicalProperties.solidFill = color.lstrip("#")
    drawn.set_categories(Reference(ws, min_col=1, min_row=2, max_row=last))
    drawn.x_axis.delete = drawn.y_axis.delete = False  # openpyxl hides them by default
    drawn.y_axis.number_format, drawn.y_axis.majorGridlines, drawn.legend.position = "0", None, "b"
    if chart["kind"] == "bar":
        drawn.x_axis.scaling.orientation = "maxMin"  # the first row on top, as in the table
    ws.add_chart(drawn, f"{chr(ord('A') + len(chart['columns']) + 1)}2")


def add_to_slide(slide, chart: dict[str, Any], box: tuple) -> None:
    """A native PowerPoint chart in `box` (left, top, width, height)."""
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Pt

    data = CategoryChartData(number_format="0")
    data.categories = [row[0] for row in chart["rows"]]
    for i in chart["plotted"]:
        data.add_series(chart["columns"][i], [row[i] for row in chart["rows"]])
    kind = XL_CHART_TYPE.BAR_CLUSTERED if chart["kind"] == "bar" else XL_CHART_TYPE.COLUMN_CLUSTERED
    drawn = slide.shapes.add_chart(kind, *box, data).chart
    drawn.has_legend, drawn.legend.position, drawn.legend.include_in_layout = True, XL_LEGEND_POSITION.BOTTOM, False
    drawn.font.size = Pt(14)
    drawn.value_axis.visible = drawn.value_axis.has_major_gridlines = False
    drawn.category_axis.reverse_order = chart["kind"] == "bar"
    drawn.plots[0].has_data_labels, drawn.plots[0].gap_width = True, 60
    for series, (_, color) in zip(drawn.plots[0].series, legend(chart), strict=True):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = RGBColor.from_string(color.lstrip("#").upper())
