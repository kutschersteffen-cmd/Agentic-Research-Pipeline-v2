"""Turns the risk sections of annual reports into a collection. Pure: reports in, documents out."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import NamedTuple

import numpy as np

from arp.domains.data_hub.public import ReportSection
from arp.domains.rd_lab.company_risks import similarity, tariffs, trend, wordings
from arp.domains.rd_lab.company_risks.categories import AREAS, CATEGORIES, KEYS, LOSSES, LOSSES_WORDS
from arp.domains.rd_lab.company_risks.contents import (
    RiskCategory,
    RiskCompany,
    RiskDetail,
    RiskMeasure,
    RiskMention,
    RiskMoved,
    RisksOverview,
    RiskTrend,
    RiskWording,
    RiskYears,
    TariffReports,
)
from arp.domains.rd_lab.company_risks.mapping import Mapped, Mapping, Text
from arp.domains.rd_lab.company_risks.measures import measures
from arp.domains.rd_lab.company_risks.statements import statements

_ENOUGH_COMPANIES = 10  # with fewer, "more often than chance" says nothing
_EXAMPLES = 40
_SHOWN = 170  # characters of a heading on the screen for the years


class Read(NamedTuple):
    """The statements of all reports, one entry per statement."""

    company: list[int]  # place in the list of reports
    texts: list[Text]


class Collection(NamedTuple):
    overview: RisksOverview
    risks: dict[str, RiskDetail]
    tariffs: TariffReports


def read(reports: Sequence[ReportSection]) -> Read:
    found = [(i, Text(s.heading, s.body, r.sector == "Financials")) for i, r in enumerate(reports) for s in statements(r.text)]
    return Read([i for i, _ in found], [t for _, t in found])


def collect(
    reports: Sequence[ReportSection], said: Read, mapped: Mapped, keep: set[str], *, with_losses: bool, on_tariffs: Sequence[ReportSection] = (),
) -> Collection:
    """`keep` are the ids of the companies in scope, `on_tariffs` all sections that speak of tariffs. How similar two risks are is measured on all reports, which makes it steadier."""
    categories = _of_each(said, mapped, with_losses=with_losses)
    names = np.zeros((len(reports), len(KEYS) + 1))
    for i, found in enumerate(categories):
        names[said.company[i], found] = 1
    kept = [i for i, r in enumerate(reports) if r.company_id in keep and names[i].any()]
    place = {report: i for i, report in enumerate(kept)}
    rows = [i for i, report in enumerate(said.company) if report in place]
    points = similarity.company_positions(names[kept]) if kept else []
    companies = [RiskCompany(company_id=reports[r].company_id, name=reports[r].name, sector=reports[r].sector, url=reports[r].url,
                             names=np.flatnonzero(names[r]).tolist(), at=at) for r, at in zip(kept, points, strict=True)]
    views = [RiskCategory(key=c.key, name=c.name, area=c.area, line=c.line, about=c.about) for c in (*CATEGORIES, *([LOSSES] if with_losses else []))]
    nowhere = [i for i in rows if not categories[i]]
    losing = [i for i in nowhere if LOSSES_WORDS.search(said.texts[i].heading)]
    compared = len(CATEGORIES)
    overview = RisksOverview(
        categories=views, areas=list(AREAS), companies=companies, statements=len(rows),
        unread=sum(r.company_id in keep for r in reports) - len({said.company[i] for i in rows}),
        uncertain=sum(mapped.uncertain(i) for i in rows), nowhere=len(nowhere),
        nowhere_examples=[said.texts[i].heading for i in nowhere[::max(1, len(nowhere) // _EXAMPLES)][:_EXAMPLES]],
        losses=len(losing), losses_companies=len({said.company[i] for i in losing}),
        wording=similarity.by_wording(mapped.vectors, np.array([c[0] if c else -1 for c in categories]), compared) if rows else None,
        naming=similarity.by_naming(names[:, :compared]) if len(reports) >= _ENOUGH_COMPANIES else None)
    per_risk: dict[int, list[int]] = defaultdict(list)
    for i in rows:
        for category in categories[i]:
            per_risk[category].append(i)
    return Collection(overview, {v.key: _detail(c, per_risk[c], said, mapped, place) for c, v in enumerate(views)},
                      tariffs.reported(on_tariffs, {c.company_id: i for i, c in enumerate(companies)}))


def _of_each(said: Read, mapped: Mapped, *, with_losses: bool) -> list[list[int]]:
    found = [mapped.categories_of(i) for i in range(len(said.texts))]
    if with_losses:
        for i, text in enumerate(said.texts):
            if not found[i] and LOSSES_WORDS.search(text.heading):
                found[i] = [len(KEYS)]
    return found


def _detail(category: int, rows: list[int], said: Read, mapped: Mapped, place: dict[int, int]) -> RiskDetail:
    if not rows:
        return RiskDetail(mentions=[], wordings=[], measures={})
    companies = [place[said.company[i]] for i in rows]
    headings, vectors = [said.texts[i].heading for i in rows], mapped.vectors[rows]
    groups = wordings.group(vectors, [str(c) for c in companies])
    mentions: dict[int, RiskMention] = {}
    for company, heading, group in zip(companies, headings, groups.tolist(), strict=True):
        mention = mentions.setdefault(company, RiskMention(company=company, heading=heading, wordings=[]))
        if group not in mention.wordings:
            mention.wordings.append(group)
    shown = []
    for g in range(int(groups.max()) + 1):
        members = np.flatnonzero(groups == g)
        typical = members[wordings.most_typical(vectors[members], [headings[m] for m in members])]
        shown.append(RiskWording(heading=headings[typical], companies=len({companies[m] for m in members})))
    return RiskDetail(mentions=sorted(mentions.values(), key=lambda m: m.company), wordings=shown, measures=_measures(category, rows, companies, said))


def _measures(category: int, rows: list[int], companies: list[int], said: Read) -> dict[str, list[RiskMeasure]]:
    found: dict[str, dict[int, str]] = defaultdict(dict)
    for i, company in zip(rows, companies, strict=True):
        for _, kind, quote in measures(said.texts[i].body, CATEGORIES[category:category + 1]):
            found[kind].setdefault(company, quote)
    return {kind: [RiskMeasure(company=c, quote=q) for c, q in sorted(quotes.items())] for kind, quotes in found.items()}


def over_the_years(sector: str, mapping: Mapping, newest: Sequence[ReportSection], older: dict[tuple[str, int], ReportSection]) -> RiskYears:
    """`older` holds the report one and two years before the newest one, by company id."""
    reports = {(r.company_id, 0): r for r in newest} | older
    said = [(trend.Named(company, year, s.heading), s.body) for (company, year), r in reports.items() for s in statements(r.text)]
    named = [s for s, _ in said]
    found = trend.compare(named, mapping.apply([Text(s.heading, body, sector == "Financials") for s, body in said]))

    def moved(companies: list[str], year: int, category: int) -> list[RiskMoved]:
        out = []
        for company in companies:
            heading = max((named[i].heading for i in found.names[company, year][category]), key=lambda h: min(len(h), 150))
            report = reports[company, year]
            out.append(RiskMoved(company_id=company, name=report.name, heading=heading[:_SHOWN], url=report.url))
        return out

    risks = {}
    for category, key in enumerate(KEYS):
        added, dropped = trend.changes(found.names, found.companies, category)
        risks[key] = RiskTrend(counts=trend.counts(found, category), added=moved(added, 0, category),
                               dropped=moved(dropped, trend.YEARS - 1, category))
    return RiskYears(sector=sector, companies=len(found.companies), of=len(newest), repeated_pct=found.repeated_pct, risks=risks)
