"""The PowerPoint and PDF of a standard report (spec fast-rfp-and-reports, slice 3): the house deck with fixed slides. A table
goes on over slides of 12 rows, sentences go five to a slide, a chart is native in PowerPoint and drawn as SVG text in the PDF."""

from __future__ import annotations

import asyncio
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from arp.reporting.browser import write_pdf
from arp.reporting.house_pptx import build_house_pptx
from arp.reporting.house_style import load_tokens
from arp.reporting.html_render import render_deck_html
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
_KIND = {"bar": ChartType.BAR, "column": ChartType.COLUMN, "line": ChartType.LINE}


@dataclass(frozen=True)
class SlideSpec:
    kind: str  # "title", "bullets", "table" or "chart"
    headline: str
    subtitle: str = ""
    items: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    chart: Chart | None = None


@dataclass
class _Built:
    deck: Deck
    datasets: list[QuantitativeDataset] = field(default_factory=list)
    charts: dict[int, Chart] = field(default_factory=dict)  # slide index -> its chart


def _chunks(items: tuple, size: int) -> list[tuple]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [()]


def _again(headline: str, n: int) -> str:
    return headline if n == 0 else f"{headline} (continued)"


def slides_of(content: ReportContent) -> list[SlideSpec]:
    """What each slide says, in order. The release check reads the file against this list."""
    out = [SlideSpec("title", content.title, f"{content.subtitle} · as of {content.as_of.isoformat()}")]
    for sec in content.sections:
        texts = tuple(sentence_text(s) for s in sec.sentences)
        if texts:
            out += [SlideSpec("bullets", _again(sec.heading, n), items=chunk) for n, chunk in enumerate(_chunks(texts, SENTENCES_PER_SLIDE))]
        if sec.table is not None:
            columns = sec.table.columns
            rows = tuple(tuple(cell_text(c) for c in r) for r in sec.table.rows)
            out += [SlideSpec("table", _again(sec.heading, n), columns=columns, rows=chunk) for n, chunk in enumerate(_chunks(rows, ROWS_PER_SLIDE))]
        if sec.chart is not None:
            out.append(SlideSpec("chart", sec.heading, chart=sec.chart))
    if content.closing:
        out.append(SlideSpec("bullets", "Data check", items=(sentence_text(content.closing),)))
    return out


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
    built.deck.slides = [_slide(s, n, built) for n, s in enumerate(slides_of(content))]
    return built


def _native_chart(frame, chart: Chart) -> None:
    """Gaps instead of zeros, the value written at every point in its format, no numbers on the value axis."""
    from pptx.chart.data import CategoryChartData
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


def render_pptx(content: ReportContent) -> bytes:
    from pptx import Presentation

    built = _build(content)
    with tempfile.TemporaryDirectory(prefix="arp_standard_") as tmp:
        path = build_house_pptx(built.deck, built.datasets, Path(tmp) / "report.pptx")
        prs = Presentation(str(path))
        for n, (slide, spec) in enumerate(zip(prs.slides, slides_of(content), strict=True)):
            if n in built.charts:
                _native_chart(next(s for s in slide.shapes if s.has_chart), built.charts[n])
            if spec.kind == "table":  # the house builder upper-cases table headers; the report says them as written
                for cell, name in zip(next(s for s in slide.shapes if s.has_table).table.rows[0].cells, spec.columns, strict=True):
                    cell.text_frame.paragraphs[0].runs[0].text = name
        prs.save(str(path))
        return path.read_bytes()


_CHART_SLOT = re.compile(r'(<div class="slot[^"]*k-chart" data-slide="(\d+)" data-slot="chart"[^>]*>)<svg.*?</svg>', re.S)
_PLAIN_TEXT = "<style>*{text-transform:none !important}</style></head>"


def deck_html(content: ReportContent) -> str:
    """The deck as one HTML page: house layout, our own charts, and the text exactly as written (no upper-casing)."""
    built = _build(content)
    html = render_deck_html(built.deck, built.datasets)
    color = load_tokens().colors("light").categorical[0]
    html = _CHART_SLOT.sub(lambda m: m.group(1) + chart_svg(built.charts[int(m.group(2))], *CHART_SIZE, color), html)
    return html.replace("</head>", _PLAIN_TEXT, 1)


def render_pdf(content: ReportContent) -> bytes:
    """Call from a worker thread: it runs its own event loop."""
    with tempfile.TemporaryDirectory(prefix="arp_standard_") as tmp:
        path = Path(tmp) / "report.pdf"
        asyncio.run(write_pdf(deck_html(content), path))
        return path.read_bytes()
