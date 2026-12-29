"""Evidence items from the three sources: the fits, the search passages and the published revenue. The rules here, not the
model, decide what an item counts for."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from arp.domains.argus.involvement.model import Block, Effect, Evidence, Fit, Item, RevenueAmount, SearchRecord, TextSource
from arp.domains.argus.involvement.rules import Activity, Meaning

_FIT_EFFECT: dict[str, Effect] = {"stated": "for", "denied": "against"}
_PASSAGE_EFFECT: dict[str | None, Effect] = {"sells": "for", "denied": "against", "own_use": "neutral", "mention": "neutral", None: "open"}


@dataclass(frozen=True)
class PublishedRevenue:
    """Published revenue of one activity id of `sch_segment_revenue`."""

    published_id: str
    low: RevenueAmount | None
    high: RevenueAmount | None
    quote: str | None
    source: TextSource


def effect_in(year: int, effect: Effect, doc_year: int | None) -> Effect:
    """`effect` for the verdict of `year`: an earlier document no longer shows involvement, one without a year denies nothing."""
    if effect in ("for", "open") and doc_year is not None and doc_year < year:
        return "neutral"
    if effect == "against" and doc_year is None:
        return "neutral"
    return effect


def _item(year: int, activity: str, effect: Effect, source: TextSource, **fields) -> Item:
    return Item(activity=activity, effect=effect_in(year, effect, source.doc_year), **source.model_dump(), **fields)


def fit_items(fits: Iterable[Fit], blocks: list[Block], year: int) -> list[Item]:
    """An item for every `stated` and `denied`. A person's answer counts for the verdict year, with the note as its text."""
    sources = {b.id: b.source for b in blocks}
    out = []
    for f in fits:
        if f.answer not in _FIT_EFFECT:
            continue
        source = sources[f.block].model_copy(update={"doc_year": year}) if f.corrected_by else sources[f.block]
        out.append(_item(year, f.activity, _FIT_EFFECT[f.answer], source, kind="fit", block=f.block, quote=f.quote, note=f.note, added_by=f.corrected_by))
    return out


def passage_items(searches: Iterable[SearchRecord], year: int) -> list[Item]:
    return [_item(year, s.activity, _PASSAGE_EFFECT[p.sort], p.source, kind="passage", quote=p.quote or p.text)
            for s in searches for p in s.passages]


def _share(amount: RevenueAmount | None, group: RevenueAmount | None) -> float | None:
    if amount is None or group is None or not group.value or amount.unit != group.unit:
        return None
    return amount.value / group.value * 100


def _published_effect(revenue: PublishedRevenue, meaning: Meaning) -> Effect:
    """Only a high value of 0 of an id that holds the whole activity denies it."""
    top = revenue.high or revenue.low
    if top and top.value:
        return "for" if meaning in ("proves", "proves_part") else "open"
    return "against" if revenue.high and meaning in ("proves", "includes") else "neutral"


def published_items(revenue: list[PublishedRevenue], activities: list[Activity], group: RevenueAmount | None, year: int) -> list[Item]:
    out = []
    for r in revenue:
        name = r.published_id.replace("_", " ").replace("oil gas", "oil and gas")
        top = r.high or r.low
        if top is None:
            continue
        for a in activities:
            if meaning := a.published_ids.get(r.published_id):
                out.append(_item(year, a.id, _published_effect(r, meaning), r.source, kind="published", quote=r.quote,
                                 note=f"Published revenue: {name}",
                                 share_low_pct=_share(r.low, group), share_high_pct=_share(top, group)))
    return out


def all_items(evidence: Evidence, revenue: list[PublishedRevenue], activities: list[Activity]) -> list[Item]:
    return [*fit_items(evidence.fits, evidence.blocks, evidence.year), *passage_items(evidence.searches, evidence.year),
            *published_items(revenue, activities, evidence.group_revenue, evidence.year)]
