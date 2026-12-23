"""The report of one company (spec fast-rfp-and-reports, slice 3): revenue, capex and R&D by year, revenue segments, votes,
engagements and sources. `metrics` and `segments` hold only the values that are shown: what is still in review or
simulated is left out and only counted."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from arp.reporting.standard.company_overview import Overview, fact_sections, figure_sections
from arp.reporting.standard.content import (
    Chart,
    Label,
    Num,
    ReportContent,
    Section,
    Sentence,
    Series,
    Table,
    empty_section,
    said,
)
from arp.reporting.standard.voting_season import Figures, VoteLine, against_items

Money = tuple[float, str]  # value, unit text


@dataclass(frozen=True)
class Segment:
    axis: str
    name: str
    value: float
    unit: str
    share_pct: float | None
    fy: int | None = None  # the year of the breakdown it is part of


@dataclass(frozen=True)
class CompanyInputs:
    name: str
    country: str | None
    sector: str | None
    metrics: dict[str, dict[int, Money]]  # metric -> year -> the value shown for that year
    segment_year: int | None
    segments: list[Segment]
    votes: Figures | None
    vote_lines: list[VoteLine]
    engagements: list[tuple[str, str, date | None]]  # theme, status, opened
    sources: list[tuple[str, int]]  # source label, values from it
    in_review: int
    simulated: int
    own_report: tuple[int, ...] = ()  # years whose capex is taken from the company's own report, not from the provider
    pending: frozenset[str] = frozenset()  # metrics with a value that is in review: the section says so instead of "No data"
    overview: Overview | None = None  # what the Overview of the company's page says


def _money(value: Money, key: str) -> Num:
    return Num(value[0], "amount", key, unit=value[1])


def _profile(c: CompanyInputs) -> Section:
    parts = [said(Label(c.name), " is a company")]
    where = [said(" in ", Label(c.country))] if c.country else []
    what = [said(", sector ", Label(c.sector))] if c.sector else []
    return Section("Profile", (tuple(p for chunk in (*parts, *where, *what, said(".")) for p in chunk),))


def _growth(values: dict[int, Money], year: int) -> Num | None:
    last, now = values.get(year - 1), values.get(year)
    if last is None or now is None or last[0] <= 0 or last[1] != now[1]:  # a change of unit is not a change of revenue
        return None
    return Num((now[0] / last[0] - 1) * 100, "pct1", f"revenue.growth.{year}")


def _in_review_note(c: CompanyInputs, *metrics: str) -> tuple[Sentence, ...]:
    """A metric with no shown value but one in review says so; the table cell alone would read as "not disclosed"."""
    if any(m in c.pending and not c.metrics.get(m) for m in metrics):
        return (said("A value is still in review and not shown."),)
    return ()


def _nothing_shown(heading: str, c: CompanyInputs, *metrics: str) -> Section:
    return Section(heading, note) if (note := _in_review_note(c, *metrics)) else empty_section(heading)


def _revenue(c: CompanyInputs) -> Section:
    values = c.metrics.get("revenue", {})
    if not values:
        return _nothing_shown("Revenue", c, "revenue")
    years = sorted(values)
    rows = tuple((Label(str(y)), _money(values[y], f"revenue.{y}"), _growth(values, y)) for y in years)
    span = range(years[0], years[-1] + 1)
    one_unit = len({u for _, u in values.values()}) == 1
    chart = Chart("column", "Year", tuple(str(y) for y in span), (Series("Revenue", tuple(_money(values[y], f"revenue.{y}") if y in values else None for y in span)),)) if one_unit else None
    sentences = ()
    if one_unit and len(years) >= 2 and values[years[0]][0] > 0 and years[-1] > years[0]:
        cagr = ((values[years[-1]][0] / values[years[0]][0]) ** (1 / (years[-1] - years[0])) - 1) * 100
        sentences = (said("Revenue changed by ", Num(cagr, "pct1", "revenue.cagr"), " a year from ", Label(str(years[0])), " to ", Label(str(years[-1])), "."),)
    return Section("Revenue", sentences, Table(("Year", "Revenue", "Growth"), rows), chart)


def _spending(c: CompanyInputs) -> Section:
    capex, rnd = c.metrics.get("capex", {}), c.metrics.get("rnd", {})
    if not (capex or rnd):
        return _nothing_shown("Capex and R&D", c, "capex", "rnd")
    cell = lambda values, key, y: _money(values[y], f"{key}.{y}") if y in values else None  # noqa: E731
    rows = tuple((Label(str(y)), cell(capex, "capex", y), cell(rnd, "rnd", y)) for y in sorted({*capex, *rnd}))
    own = (said("Capex of ", Label(", ".join(map(str, c.own_report))), " is taken from the company's report, not from the data provider."),) if c.own_report else ()
    return Section("Capex and R&D", (*own, *_in_review_note(c, "capex", "rnd")), Table(("Year", "Capex", "R&D"), rows))


def _segments(c: CompanyInputs) -> Section:
    if not c.segments:
        return empty_section("Revenue by segment")
    rows = tuple(
        (Label(s.axis.replace("_", " ") + (f", FY{s.fy}" if c.segment_year is None and s.fy else "")), Label(s.name), Num(s.value, "amount", f"segment.{s.axis}.{s.name}", unit=s.unit),
         Num(s.share_pct, "pct1", f"segment.{s.axis}.{s.name}.share") if s.share_pct is not None else None)
        for s in c.segments
    )
    note = (said("Revenue of the financial year ", Label(str(c.segment_year)), "."),) if c.segment_year else ()
    return Section("Revenue by segment", note, Table(("Axis", "Segment", "Revenue", "Share"), rows))


def _votes(c: CompanyInputs) -> Section:
    f = c.votes
    if f is None or not f.items:
        return empty_section("Votes")
    line = said(Num(f.meetings, "int", "votes.meetings"), " meeting in the votes data: " if f.meetings == 1 else " meetings in the votes data: ",
                Num(f.items, "int", "votes.items"), " items, ", Num(f.against_management, "int", "votes.against"), " against management (",
                Num(f.against_pct, "pct1", "votes.against_pct"), ").")
    listed = against_items(c.vote_lines)
    return Section("Votes", (line,), listed.table)


def _engagements(c: CompanyInputs) -> Section:
    if not c.engagements:
        return empty_section("Engagements")
    rows = tuple((Label(t), Label(s), Label(o.isoformat()) if o else None) for t, s, o in c.engagements)
    return Section("Engagements", table=Table(("Theme", "Status", "Opened"), rows))


def not_shown(c: CompanyInputs) -> Section | None:
    lines = []
    if c.in_review:
        n = Num(c.in_review, "int", "facts.in_review")
        lines.append(said(n, " value is still in review and not shown" if c.in_review == 1 else " values are still in review and not shown"))
    if c.simulated:
        n = Num(c.simulated, "int", "facts.simulated")
        lines.append(said(n, " simulated value is not shown" if c.simulated == 1 else " simulated values are not shown"))
    return Section("Not shown", tuple(lines)) if lines else None


def _sources(c: CompanyInputs) -> Section:
    if not c.sources:
        return empty_section("Sources")
    return Section("Sources", table=Table(("Source", "Values"), tuple((Label(s), Num(n, "int", f"source.{s}")) for s, n in c.sources)))


def build(c: CompanyInputs, as_of: date) -> ReportContent:
    figures, facts = (figure_sections(c.overview), fact_sections(c.overview)) if c.overview else ([], [])
    sections = [_profile(c), *figures, _revenue(c), _spending(c), _segments(c), *facts, _votes(c), _engagements(c), _sources(c), not_shown(c)]
    return ReportContent(c.name, "Company report", as_of, tuple(s for s in sections if s is not None))
