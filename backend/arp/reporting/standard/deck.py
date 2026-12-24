"""The PowerPoint and PDF of a standard report (spec fast-rfp-and-reports, slice 3): the house deck with fixed slides. A table
goes on over slides of 12 rows, sentences go five to a slide, a chart is native in PowerPoint and drawn as SVG text in the PDF."""

from __future__ import annotations

import asyncio
import re
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from arp.reporting.browser import write_pdf
from arp.reporting.house_pptx import build_house_pptx
from arp.reporting.house_style import load_tokens
from arp.reporting.html_render import render_deck_html
from arp.reporting.standard.blocks import clean
from arp.reporting.standard.chart_svg import chart_svg
from arp.reporting.standard.content import Chart, ReportContent, cell_text, excel_format, sentence_text
from arp.schemas.reporting import (
    ChartSpec,
    ChartType,
    ColumnKind,
    DatasetColumn,
    Deck,
    QuantitativeDataset,
    SlideContent,
    TableSpec,
)

ROWS_PER_SLIDE = 12
SENTENCES_PER_SLIDE = 5
CHART_SIZE = (1728, 489)  # the `full` chart slot of the house layout
TABLE_PX, PAD_PX = 1728, 26  # the table slot's width and a cell's padding; table text is 20 px
_KIND = {"bar": ChartType.BAR, "column": ChartType.COLUMN, "line": ChartType.LINE}


@dataclass(frozen=True)
class SlideSpec:
    kind: str  # "title", "bullets", "table" or "chart"
    headline: str
    subtitle: str = ""
    items: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    widths: tuple[float, ...] = ()  # each column's share of the table, which sizes it in the file
    chart: Chart | None = None


@dataclass
class _Built:
    deck: Deck
    datasets: list[QuantitativeDataset] = field(default_factory=list)
    charts: dict[int, Chart] = field(default_factory=dict)  # slide index -> its chart
    specs: list[SlideSpec] = field(default_factory=list)


def _chunks(items: tuple, size: int) -> list[tuple]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [()]


def _again(headline: str, n: int) -> str:
    return headline if n == 0 else f"{headline} (continued)"


def _px(text: str, header: bool = False) -> int:
    """How wide a text is at most in the table's 20 px font; headers are spaced out, capitals are wider."""
    return sum(16 if header or c.isupper() or c in "MWmw…%" else 12 for c in text)


def _cut_to(text: str, px: int) -> str:
    if _px(text) <= px:
        return text
    while text and _px(text + "…") > px:
        text = text[:-1]
    return text + "…"


def _fit(columns: tuple[str, ...], rows: list[tuple[str, ...]]) -> tuple[list[tuple[str, ...]], tuple[float, ...]]:
    """Every cell on one line, so 12 rows fit a slide. A column gets the width its text asks for; only when that is too
    much do the widest columns shrink to one common width, so dates and numbers are never cut. Excel has the full texts."""
    want = [max([_px(c, header=True), *(_px(r[i]) for r in rows)]) for i, c in enumerate(columns)]
    room, left = TABLE_PX - PAD_PX * len(columns), len(columns)
    limit = room
    for w in sorted(want):
        limit = room // left
        if w > limit:
            break
        room, left = room - w, left - 1
    widths = [min(w, limit) if left else w for w in want]
    cut = [tuple(_cut_to(t, widths[i]) for i, t in enumerate(r)) for r in rows]
    total = sum(widths) + PAD_PX * len(widths)
    return cut, tuple((w + PAD_PX) / total for w in widths)


_BIDI_OVERRIDES = re.compile("[\u202a-\u202e\u2066-\u2069]")
_NOT_XML = re.compile("[\x7f-\x9f\ud800-\udfff\ufffe\uffff]")  # one of these in a chart label aborts the whole process


def _text(text: str) -> str:
    """Text as the files can hold it: a control character is written as "_x0007_" by PowerPoint and dropped by the PDF, and a
    bidi override turns the text after it round in the PDF (and can make a name read as another)."""
    return _NOT_XML.sub("", _BIDI_OVERRIDES.sub("", clean(text))).replace("\r", " ")


def _clean(spec: SlideSpec) -> SlideSpec:
    chart = spec.chart and replace(spec.chart, categories=tuple(_text(c) for c in spec.chart.categories))
    return replace(spec, headline=_text(spec.headline), subtitle=_text(spec.subtitle), items=tuple(map(_text, spec.items)),
                   columns=tuple(map(_text, spec.columns)), rows=tuple(tuple(map(_text, r)) for r in spec.rows), chart=chart)


def slides_of(content: ReportContent) -> list[SlideSpec]:
    """What each slide says, in order. The release check reads the file against this list."""
    out = [SlideSpec("title", content.title, f"{content.subtitle} · as of {content.as_of.isoformat()}")]
    for sec in content.sections:
        texts = tuple(sentence_text(s) for s in sec.sentences)
        if texts:
            out += [SlideSpec("bullets", _again(sec.heading, n), items=chunk) for n, chunk in enumerate(_chunks(texts, SENTENCES_PER_SLIDE))]
        if sec.table is not None:
            columns = sec.table.columns
            fitted, widths = _fit(columns, [tuple(cell_text(c) for c in r) for r in sec.table.rows])
            out += [SlideSpec("table", _again(sec.heading, n), columns=columns, rows=chunk, widths=widths) for n, chunk in enumerate(_chunks(tuple(fitted), ROWS_PER_SLIDE))]
        if sec.chart is not None:
            out.append(SlideSpec("chart", sec.heading, chart=sec.chart))
    if content.closing:
        out.append(SlideSpec("bullets", "Data check", items=(sentence_text(content.closing),)))
    return [_clean(spec) for spec in out]


def _chart_dataset(chart: Chart, name: str) -> tuple[QuantitativeDataset, ChartSpec]:
    series = chart.series[0]
    columns = [DatasetColumn(name="category", kind=ColumnKind.CATEGORY), DatasetColumn(name=series.name, kind=ColumnKind.NUMBER)]
    rows = [{"category": c, series.name: None if v is None else v.value} for c, v in zip(chart.categories, series.values, strict=True)]
    ds = QuantitativeDataset(dataset_id=name, name=name, columns=columns, rows=rows)
    return ds, ChartSpec(dataset_id=name, chart_type=_KIND[chart.kind], category_column="category", value_columns=[series.name])


def _slide(spec: SlideSpec, n: int, built: _Built) -> SlideContent:
    if spec.kind == "title":
        return SlideContent(headline=spec.headline, layout="title", variant="plain", slots={"title": spec.headline, "subtitle": spec.subtitle})
    if spec.kind == "bullets":
        return SlideContent(headline=spec.headline, layout="bullets", variant="five", slots={"items": list(spec.items)})
    if spec.kind == "table":
        rows = [dict(zip(spec.columns, r, strict=True)) for r in spec.rows]
        ds = QuantitativeDataset(dataset_id=f"t{n}", name=f"t{n}", columns=[DatasetColumn(name=c, kind=ColumnKind.CATEGORY) for c in spec.columns], rows=rows)
        built.datasets.append(ds)
        return SlideContent(headline=spec.headline, layout="table", variant="compact", table=TableSpec(dataset_id=ds.dataset_id, max_rows=ROWS_PER_SLIDE))
    ds, chart = _chart_dataset(spec.chart, f"c{n}")
    built.datasets.append(ds)
    built.charts[n] = spec.chart
    return SlideContent(headline=spec.headline, layout="chart_takeaway", variant="full", slots={"takeaway": ""}, chart=chart)


def _build(content: ReportContent) -> _Built:
    built = _Built(Deck(title=content.title, subtitle=content.subtitle, slides=[]))
    built.specs = slides_of(content)
    built.deck.slides = [_slide(s, n, built) for n, s in enumerate(built.specs)]
    return built


def _native_chart(frame, chart: Chart) -> None:
    """Gaps instead of zeros, the value written at every point in its format, no numbers on the value axis."""
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_TICK_LABEL_POSITION

    first = next((v for v in chart.series[0].values if v is not None), None)
    pattern = excel_format(first) if first else "General"
    data = CategoryChartData(number_format=pattern)
    data.categories = list(chart.categories)
    data.add_series(chart.series[0].name, [None if v is None else v.value for v in chart.series[0].values])
    frame.chart.replace_data(data)
    plot = frame.chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.show_value = True
    plot.data_labels.number_format = pattern
    plot.data_labels.number_format_is_linked = False
    frame.chart.value_axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    frame.chart.value_axis.has_major_gridlines = False
    if chart.color:
        fill = plot.series[0].format.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(chart.color.lstrip("#"))


def _widths(table, shares: tuple[float, ...]) -> None:
    """The columns take the table's width in the shares of their text."""
    full = table.width  # read once: python-pptx sets it to the sum of the columns on every change below
    for col, share in zip(table.table.columns, shares, strict=True):
        col.width = int(full * share)


def render_pptx(content: ReportContent) -> bytes:
    from pptx import Presentation

    built = _build(content)
    with tempfile.TemporaryDirectory(prefix="arp_standard_") as tmp:
        path = build_house_pptx(built.deck, built.datasets, Path(tmp) / "report.pptx")
        prs = Presentation(str(path))
        for n, (slide, spec) in enumerate(zip(prs.slides, built.specs, strict=True)):
            if n in built.charts:
                _native_chart(next(s for s in slide.shapes if s.has_chart), built.charts[n])
            if spec.kind == "table":  # the house builder upper-cases table headers; the report says them as written
                table = next(s for s in slide.shapes if s.has_table)
                for cell, name in zip(table.table.rows[0].cells, spec.columns, strict=True):
                    cell.text_frame.paragraphs[0].runs[0].text = name
                _widths(table, spec.widths)
        prs.save(str(path))
        return path.read_bytes()


_CHART_SLOT = re.compile(r'(<div class="slot[^"]*k-chart" data-slide="(\d+)" data-slot="chart"[^>]*>)<svg.*?</svg>', re.S)
_PLAIN_TEXT = "*{text-transform:none !important}"


def _column_css(specs: list[SlideSpec]) -> str:
    return "".join(
        f'.slot[data-slide="{n}"] table{{table-layout:fixed}}'
        + "".join(f'.slot[data-slide="{n}"] :is(th,td):nth-child({i + 1}){{width:{w:.1%}}}' for i, w in enumerate(spec.widths))
        for n, spec in enumerate(specs)
        if spec.kind == "table"
    )


def deck_html(content: ReportContent) -> str:
    """The deck as one HTML page: house layout, our own charts, and the text exactly as written (no upper-casing)."""
    built = _build(content)
    html = render_deck_html(built.deck, built.datasets)
    color = load_tokens().colors("light").categorical[0]
    html = _CHART_SLOT.sub(lambda m: m.group(1) + chart_svg(built.charts[int(m.group(2))], *CHART_SIZE, color), html)
    return html.replace("</head>", f"<style>{_PLAIN_TEXT}{_column_css(built.specs)}</style></head>", 1)


def render_pdf(content: ReportContent) -> bytes:
    """Call from a worker thread: it runs its own event loop."""
    with tempfile.TemporaryDirectory(prefix="arp_standard_") as tmp:
        path = Path(tmp) / "report.pdf"
        asyncio.run(write_pdf(deck_html(content), path))
        return path.read_bytes()
