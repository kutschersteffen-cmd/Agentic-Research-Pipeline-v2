"""The charts of the UK Stewardship Code report and their pictures (spec `uk-stewardship-report`, slice 4). A chart is a widget
of Voting Analytics or of the engagement figures under a section of the report. The browser draws it; when the report is sent,
its pictures are kept, so that later files show what the reader read."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.dashboards import FigureWidget
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_sections import UK_CODE
from arp.domains.stewardiq.vote_dashboard_files import Cell, ExportWidget, checked_png
from arp.domains.stewardiq.vote_dashboards import Widget, WidgetFilters

NAMESPACE = "engagement_report_pictures"
MAX_CHARTS = 30
MAX_ROWS = 200
MAX_PNG = 4 * 1024 * 1024  # characters of base64
MAX_WORDS = 200_000  # characters
MISSING = "The picture of a chart is missing."
Palette = Literal["App", "Lavender Press", "Newsprint", "Night Edition", "Gazette Mono", "Swiss Poster", "Forest Ochre", "Riso Pastel"]
_SECTIONS = {s.key for s in UK_CODE}
_ID = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class _Chart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: _ID
    section: str
    palette: Palette = "App"
    values: bool = True  # the numbers stand on the chart
    filters: WidgetFilters = WidgetFilters()  # of a chart of votes; without a year and a source it counts our own votes of the report's year

    @model_validator(mode="after")
    def _known_section(self):
        if self.section not in _SECTIONS:
            raise ValueError(f"This report has no section {self.section}.")
        return self


class VotesChart(_Chart):
    source: Literal["votes"]
    widget: Widget


class DeskChart(_Chart):
    source: Literal["desk"]
    widget: FigureWidget


ReportChart = Annotated[VotesChart | DeskChart, Field(discriminator="source")]


class ReportPicture(ExportWidget):
    """A chart as the browser drew it: its rows and, unless it is a table, its picture."""

    chart_id: str
    rows: Annotated[list[list[Cell]], Field(max_length=MAX_ROWS)]
    png: Annotated[str, StringConstraints(max_length=MAX_PNG)] | None = None
    words: Annotated[str, StringConstraints(max_length=MAX_WORDS)] = ""  # what the picture says, names in full

    @model_validator(mode="after")
    def _is_a_picture(self):
        _ = self.image
        return self

    @property
    def image(self) -> tuple[bytes, tuple[int, int]] | None:
        """The picture and its size in pixels."""
        return checked_png(self)

    def says(self, as_table: bool) -> str:
        """Every word a reader of the file sees: of the picture, or of the rows where they are shown or the picture has no words."""
        shown = [self.words] if self.png and self.words and not as_table else [c for row in self.rows for c in row if isinstance(c, str)]
        return "\n".join([self.title, self.subtitle or "", *self.columns, *shown])


def first_charts() -> list[ReportChart]:
    """What a report starts with when there is none before it."""
    def desk(kind: str, title: str) -> DeskChart:
        return DeskChart(id=uuid4().hex, section="p3", source="desk", widget=FigureWidget(title=title, kind=kind, chart="ranking"))

    def votes(group: str, title: str) -> VotesChart:
        return VotesChart(id=uuid4().hex, section="p4", source="votes", widget=Widget(title=title, group_by=group, measure="against_pct", chart="ranking"))

    return [desk("steps", "What engagements with a goal led to"), desk("by_theme", "Engagements by theme"), desk("contacts", "Contacts by kind"),
            votes("category", "Share against management by category"), votes("region", "Share against management by region")]


def shows_holdings(chart: ReportChart) -> bool:
    return chart.source == "desk" and chart.widget.kind.startswith("emissions")


def changed_charts(before: list[ReportChart], charts: list[ReportChart], sees_holdings: bool) -> list[ReportChart]:
    """A person who may not see holdings keeps a chart of them, but adds none."""
    if len({c.id for c in charts}) < len(charts):
        raise DeskError(422, "Two charts have the same id.")
    there = {c.id for c in before if shows_holdings(c)}
    if not sees_holdings and any(shows_holdings(c) and c.id not in there for c in charts):
        raise DeskError(403, "You may not see holdings.")
    return charts


def pictures_of(charts: list[ReportChart], sent: Iterable[ReportPicture]) -> list[ReportPicture]:
    """One picture per chart, in the order of the charts."""
    by_chart = {p.chart_id: p for p in sent}
    if any(c.id not in by_chart for c in charts):
        raise DeskError(422, MISSING)
    return [by_chart[c.id] for c in charts]


class KeptPictures:
    """The pictures of one sending of a report, apart from the report, whose document every list reads."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def keep(self, pictures: list[ReportPicture]) -> str:
        key = uuid4().hex
        self._repo.put(key, {"pictures": [p.model_dump(mode="json") for p in pictures]})
        return key

    def get(self, key: str) -> list[ReportPicture]:
        return [ReportPicture.model_validate(p) for p in (self._repo.get(key) or {"pictures": []})["pictures"]]

    def drop(self, key: str) -> None:
        self._repo.delete(key)
