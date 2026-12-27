"""Segment financials from dimensional XBRL facts: one row per segment per metric, latest fiscal year only."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from itertools import combinations

from arp.ingestion.esef import DimFact, parse_ixbrl_dimensional
from arp.ingestion.xbrl import CAPEX_TAGS, REVENUE_TAGS, RND_TAGS, _full_year
from arp.ingestion.xbrl_models import fiscal_year_of
from arp.ingestion.xbrl_revenue import NET_OF_INTEREST, REGULATED, total_tag
from arp.storage.xbrl_models import Market, SegmentRow
from arp.storage.xbrl_store import XbrlStore
from arp.xbrl_pipeline.required import IFRS_CAPEX_TAGS, IFRS_REVENUE_TAGS


def _us(*names: str) -> list[str]:
    return [f"us-gaap:{n}" for n in names]


def _ifrs(*names: str) -> list[str]:
    return [f"ifrs-full:{n}" for n in names]


# Every name not already in the code was checked against the us-gaap 2026 / ifrs-full 2025 snapshots.
SEC_METRICS: list[tuple[str, list[str]]] = [
    ("revenue", _us(*REVENUE_TAGS, REGULATED, NET_OF_INTEREST, "SupplementaryInsuranceInformationPremiumRevenue")),  # the last: insurers
    ("capex", _us(*CAPEX_TAGS)),
    ("rnd", _us(*RND_TAGS)),
    ("opex", _us("OperatingExpenses", "CostsAndExpenses")),
    ("cost_of_revenue", _us("CostOfRevenue", "CostOfGoodsAndServicesSold")),
    ("sga", _us("SellingGeneralAndAdministrativeExpense")),
]
ESEF_METRICS: list[tuple[str, list[str]]] = [  # no opex: IFRS has no total operating expense concept
    ("revenue", _ifrs(*IFRS_REVENUE_TAGS)),
    ("capex", _ifrs(*IFRS_CAPEX_TAGS, "AdditionsToNoncurrentAssets")),  # IFRS 8 additions as fallback
    ("rnd", _ifrs("ResearchAndDevelopmentExpense")),
    ("cost_of_revenue", _ifrs("CostOfSales")),
    ("sga", _ifrs("SellingGeneralAndAdministrativeExpense")),
]
# ESEF product/geography axes checked against full_ifrs-cor_2025-03-27.xsd.
AXES: dict[str, dict[str, str]] = {
    "sec": {"segment": "us-gaap:StatementBusinessSegmentsAxis", "product": "srt:ProductOrServiceAxis",
            "geography": "srt:StatementGeographicalAxis"},
    "esef": {"segment": "ifrs-full:SegmentsAxis", "product": "ifrs-full:ProductsAndServicesAxis",
             "geography": "ifrs-full:GeographicalAreasAxis"},
}
_STANDARD_PREFIXES = ("us-gaap:", "srt:", "ifrs-full:")
NOTE_CONCEPTS = {"sec": "us-gaap:SegmentReportingDisclosureTextBlock",
                 "esef": "ifrs-full:DisclosureOfOperatingSegmentsExplanatory"}
# Filers like Apple tag every segment fact with this pair as well; any other second dimension is dropped.
_CONSOLIDATION = "srt:ConsolidationItemsAxis"
_OPERATING = {_CONSOLIDATION: "us-gaap:OperatingSegmentsMember"}
_ELIMINATIONS = {f"{p}:{n}" for p in ("us-gaap", "srt")
                 for n in ("ConsolidationEliminationsMember", "IntersegmentEliminationMember")}
_CORPORATE_ONLY = {f"{p}:{n}" for p in ("us-gaap", "srt")
                   for n in ("CorporateAndOtherMember", "CorporateMember", "CorporateNonSegmentMember")
                   } | {"ifrs-full:AllOtherSegmentsMember"}
_RECONCILING = _ELIMINATIONS | {f"{p}:{n}" for p in ("us-gaap", "srt")
                                for n in ("CorporateNonSegmentMember", "SegmentReconcilingItemsMember")}


def segment_name(member: str) -> str:
    name = re.sub(r"Member$", "", member.rpartition(":")[2])
    name = re.sub(r"Segment$", "", name)
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)


def _kept(f: DimFact, axis: str) -> bool:
    rest = {a: m for a, m in f.dims.items() if a != axis}
    return (axis in f.dims and rest in ({}, _OPERATING) and bool(f.period_start)
            and _full_year({"start": f.period_start, "end": f.period_end}))


def _us_plus_abroad(dim_facts: list[DimFact], axis: str, geography: str) -> list[DimFact]:
    """Exxon Mobil states each segment only for the US and for abroad: their sum, for segments that have both."""
    halves: dict[tuple, dict[str, DimFact]] = {}
    for f in dim_facts:
        if set(f.dims) == {axis, geography} and f.period_start and _full_year({"start": f.period_start, "end": f.period_end}):
            halves.setdefault((f.concept, f.dims[axis], f.period_end), {})[f.dims[geography]] = f
    return [replace(half["country:US"], value=sum(f.value for f in half.values()), dims={axis: member})
            for (_, member, _), half in halves.items() if set(half) == {"country:US", "us-gaap:NonUsMember"}]


def _reconciling(dim_facts: list[DimFact], concept: str, year: int) -> float:
    by_member: dict[str, float] = {}
    for f in dim_facts:
        m = f.dims.get(_CONSOLIDATION)
        if (f.concept == concept and len(f.dims) == 1 and m in _RECONCILING and fiscal_year_of(f.period_end) == year
                and f.period_start and _full_year({"start": f.period_start, "end": f.period_end})):
            by_member.setdefault(m, -abs(f.value) if m in _ELIMINATIONS else f.value)
    return sum(by_member.values())


def _drop_total_and_corporate(by_member: dict[str, DimFact]) -> dict[str, DimFact]:
    """Drop the first member equal (within 0.5%) to the sum of the others, then a lone corporate member."""
    for m, f in by_member.items():
        others = sum(g.value for k, g in by_member.items() if k != m)
        if len(by_member) > 1 and abs(f.value - others) <= 0.005 * abs(others):
            by_member = {k: g for k, g in by_member.items() if k != m}
            break
    return {} if list(by_member) in ([m] for m in _CORPORATE_ONLY) else by_member


def _without_subtotals(by_member: dict[str, DimFact], own_eliminations: dict[str, float], total: float | None) -> dict[str, DimFact]:
    """Where the segments add up to more than the company, drops a member that is exactly the sum of two or three others, less
    what it eliminates itself (Southern's "Electric Utilities" beside its two parts)."""
    values = {m: f.value for m, f in by_member.items()}
    if not total or sum(values.values()) <= total * 1.01 or len(values) > 12:
        return by_member
    out = dict(by_member)
    for m, value in values.items():
        parts = [v for k, v in values.items() if k != m and 0 < v < value]
        goal = value - own_eliminations.get(m, 0)
        if any(abs(sum(c) - goal) < 1 for n in (2, 3) for c in combinations(parts, n)):
            del out[m]
    return out


def _members(facts: list[DimFact], axis: str, concept: str, total: float | None) -> dict[str, DimFact]:
    """The segments of one concept, a fact printed twice once. Filers that state them both plainly and as operating segments
    may name or group them differently in the two (UnitedHealth's "Total Optum"): then the operating segments alone count,
    if they come closer to the company's total."""
    mine = [f for f in facts if f.concept == concept]
    every: dict[str, DimFact] = {}
    for f in mine:
        every.setdefault(f.dims[axis], f)
    operating = {m: f for m, f in ((f.dims[axis], f) for f in reversed(mine)) if len(f.dims) > 1}
    if total and 1 < len(operating) < len(every) and _distance(operating, total) < _distance(every, total):
        return {m: operating[m] for m in every if m in operating}
    return every


def _distance(by_member: dict[str, DimFact], total: float) -> float:
    return abs(sum(f.value for f in by_member.values()) - total)


def _segments_of(facts: list[DimFact], dim_facts: list[DimFact], axis: str, metric: str, concepts: list[str],
                 totals: dict[tuple[str, int], float], year: int) -> tuple[str, dict[str, DimFact]]:
    """The concept that states the metric by segment, and its members: the first in list order, for revenue the one that comes
    closest to the company's revenue, since a filer may also tag a part of it by segment (PNC's fees)."""
    found, between = {}, {}
    for concept in concepts:
        own = _own_eliminations(dim_facts, axis, concept, year)
        between[concept] = _reconciling(dim_facts, concept, year) or sum(own.values())
        total = totals.get((concept, year))
        gross = total and total - between[concept]  # what the segments add up to, sales to each other included
        if members := _members(facts, axis, concept, gross):
            found[concept] = _without_subtotals(members, own, gross)
    if not found:
        return concepts[0], {}
    company = _company_revenue(totals, concepts, year) if metric == "revenue" else 0
    concept = min(found, key=lambda c: _distance(found[c], company - between[c])) if company else next(iter(found))
    return concept, found[concept]


def _company_revenue(totals: dict[tuple[str, int], float], concepts: list[str], year: int) -> float:
    """The company's total revenue of the year, 0 when no concept states one."""
    values = {c.removeprefix("us-gaap:"): v for (c, y), v in totals.items() if y == year}
    return values.get(total_tag(values) or "") or max((totals.get((c, year), 0) for c in concepts), default=0)


def _own_eliminations(dim_facts: list[DimFact], axis: str, concept: str, year: int) -> dict[str, float]:
    """What each segment eliminates of its own sales to others, as a negative number."""
    return {f.dims[axis]: -abs(f.value) for f in dim_facts
            if f.concept == concept and set(f.dims) == {axis, _CONSOLIDATION} and f.dims[_CONSOLIDATION] in _ELIMINATIONS
            and fiscal_year_of(f.period_end) == year and f.period_start and _full_year({"start": f.period_start, "end": f.period_end})}


def build_segments(dim_facts: list[DimFact], totals: dict[tuple[str, int], float], *, market: Market,
                   company_id: str, accession: str | None, fiscal_year: int | None = None) -> list[SegmentRow]:
    """`totals`: (concept, fiscal year) -> the non-dimensional full-year value."""
    kept = {kind: [f for f in dim_facts if _kept(f, axis)] for kind, axis in AXES[market].items()}
    metrics = SEC_METRICS if market == "sec" else ESEF_METRICS
    if market == "sec" and not any(f.concept in metrics[0][1] for f in kept["segment"]):
        kept["segment"] += _us_plus_abroad(dim_facts, AXES["sec"]["segment"], AXES["sec"]["geography"])
    if not any(kept.values()):
        return []
    # one year per filing, so product and geography rows never disagree with segment rows
    year = fiscal_year or max(fiscal_year_of(f.period_end) for f in kept["segment"] or sum(kept.values(), []))
    rows = []
    for kind, axis in AXES[market].items():
        facts = [f for f in kept[kind] if fiscal_year_of(f.period_end) == year]
        for metric, concepts in metrics if kind == "segment" else metrics[:1]:  # revenue only off-segment
            if kind == "segment":
                concept, by_member = _segments_of(facts, dim_facts, axis, metric, concepts, totals, year)
                groups = {None: _drop_total_and_corporate(by_member)}
                rec = _reconciling(dim_facts, concept, year)
            else:
                concept, groups = _breakdowns(facts, axis, kind, concepts)
                rec = None
            total = totals.get((concept, year))
            for level, by_member in groups.items():
                seg_sum = sum(f.value for f in by_member.values()) + (rec or 0)
                match = bool(total) and abs(seg_sum - total) / abs(total) <= 0.01
                if metric == "revenue" and kind == "segment" and total:  # premiums or fees by segment are not the group's revenue (Progressive)
                    match = match and total >= _company_revenue(totals, concepts, year) * 0.99
                rows += [SegmentRow(
                    company_id=company_id, market=market, fiscal_year=year, metric=metric, concept=concept,
                    axis=axis, member=member, segment=segment_name(member), value=f.value, unit=f.unit,
                    period_start=f.period_start, period_end=f.period_end, accession=accession,
                    sum_matches_total=match, reconciling=rec, axis_kind=kind, level=level,
                ) for member, f in by_member.items()]
    return rows


def _breakdowns(facts: list[DimFact], axis: str, kind: str, concepts: list[str]) -> tuple[str, dict[str | None, dict[str, DimFact]]]:
    """The first concept that is broken down by product or geography, and its members; products by level."""
    for concept in concepts:
        groups: dict[str | None, dict[str, DimFact]] = {}
        for f in facts:
            if f.concept == concept:
                member = f.dims[axis]
                level = None if kind != "product" else "standard" if member.startswith(_STANDARD_PREFIXES) else "company"
                groups.setdefault(level, {}).setdefault(member, f)  # a fact printed twice is one row
        if groups:
            return concept, groups
    return concepts[0], {}


_XL, _LINK = "{http://www.w3.org/1999/xlink}", "{http://www.xbrl.org/2003/linkbase}"
_STD_LABEL = "http://www.xbrl.org/2003/role/label"
_STANDARD_PREFIXES = ("us-gaap:", "srt:", "ifrs-full:", "country:")


def _clean_label(text: str) -> str:
    text = re.sub(r"\s*\[Member\]$", "", text.strip())
    return re.sub(r"\s+Segment$", "", text, flags=re.IGNORECASE).strip()


def label_map(xml: bytes) -> dict[str, str]:
    """Concept (x:AlphaMember) -> cleaned standard English label from a label linkbase; en-US beats other en*."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return {}  # a broken label file leaves every row derived
    locs = {e.get(f"{_XL}label"): e.get(f"{_XL}href", "").partition("#")[2].replace("_", ":", 1)
            for e in root.iter(f"{_LINK}loc")}
    to_concepts: dict[str, list[str]] = {}
    for arc in root.iter(f"{_LINK}labelArc"):
        if arc.get(f"{_XL}from") in locs:
            to_concepts.setdefault(arc.get(f"{_XL}to"), []).append(locs[arc.get(f"{_XL}from")])
    out: dict[str, str] = {}
    exact: set[str] = set()
    for e in root.iter(f"{_LINK}label"):
        lang = e.get("{http://www.w3.org/XML/1998/namespace}lang", "")
        if e.get(f"{_XL}role") != _STD_LABEL or not lang.lower().startswith("en"):
            continue
        for concept in to_concepts.get(e.get(f"{_XL}label"), []):
            if concept not in exact and (lang == "en-US" or concept not in out):
                out[concept] = _clean_label(e.text or "")
                if lang == "en-US":
                    exact.add(concept)
    return out


def _labelled(r: SegmentRow, labels: dict[str, str] | None) -> dict:
    label = (labels or {}).get(r.member)
    if not label or r.member.startswith(_STANDARD_PREFIXES):
        return {}
    return {"segment": label, "segment_source": "label"}


def sec_segments(xhtml: bytes, *, company_id: str, accession: str | None,
                 form: str | None = None, labels: dict[str, str] | None = None) -> tuple[list[SegmentRow], str | None]:
    """An annual report's segment rows and note text (None when it has none), read with the US-GAAP or the
    IFRS concept set, whichever yields more rows (a tie goes to US-GAAP)."""
    facts, dim_facts, texts = parse_ixbrl_dimensional(xhtml)
    totals: dict[tuple[str, int], float] = {}
    for f in facts:
        if f.period_start and _full_year({"start": f.period_start, "end": f.period_end}):
            totals.setdefault((f.concept, fiscal_year_of(f.period_end)), f.value)
    us, ifrs = (build_segments(dim_facts, totals, market=m, company_id=company_id, accession=accession)
                for m in ("sec", "esef"))
    win, rows = ("esef", ifrs) if len(ifrs) > len(us) else ("sec", us)
    return [r.model_copy(update={"market": "sec", "form": form, **_labelled(r, labels)}) for r in rows], texts.get(NOTE_CONCEPTS[win]) or None


def store_segments(store: XbrlStore, key: str, rows: list[SegmentRow], note: str | None) -> None:
    store.write_segments(key, rows)
    store.write_segment_note(key, note)
    counts = {k: sum(r.axis_kind == k for r in rows) for k in ("segment", "product", "geography")}
    store.update_meta(key, segment_count=counts["segment"], product_count=counts["product"],
                      geography_count=counts["geography"], segment_note_chars=len(note or ""))


def write_segments_sec(key: str, store: XbrlStore, company_id: str) -> None:
    """Segments from the stored annual report; none when it is missing or not inline XBRL."""
    meta, path = store.report_meta(key), store.file_path(key, "report")
    rows, note = ([], None)
    if meta and meta.inline_xbrl and path:
        lab = store.file_path(key, "labels")
        rows, note = sec_segments(path.read_bytes(), company_id=company_id, accession=meta.accession,
                                  form=meta.form, labels=label_map(lab.read_bytes()) if lab else None)
    store_segments(store, key, rows, note)
