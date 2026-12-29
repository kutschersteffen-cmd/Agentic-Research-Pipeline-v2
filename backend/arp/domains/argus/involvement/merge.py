"""What people did to the evidence of a company outlives a new collection."""

from __future__ import annotations

from arp.domains.argus.involvement.model import Block, DroppedCorrection, Evidence, Fit, Item


def _key(item: Item) -> tuple:
    """The same evidence in a later collection. One sentence can hold the revenue of two published ids: their notes tell them apart."""
    return item.activity, item.doc_id, item.quote, item.kind == "published" and item.note


def keep_items(new: list[Item], old: list[Item]) -> list[Item]:
    """`new` with the rejections of `old`, plus the items an analyst added. An item of a corrected fit is not among those:
    it is made again from the fit."""
    rejected = {_key(i): i.rejected_by for i in old if i.rejected_by}
    return [*(i.model_copy(update={"rejected_by": rejected.get(_key(i))}) for i in new), *(i for i in old if i.kind == "analyst")]


def keep_corrections(fits: list[Fit], blocks: list[Block], old: Evidence) -> tuple[list[Fit], list[DroppedCorrection]]:
    """`fits` with the answers people gave, where a block with the same kind, segment and text exists; the others as dropped."""
    now = {(b.kind, b.segment, b.text): b.id for b in reversed(blocks)}
    before = {b.id: b for b in old.blocks}
    kept: dict[tuple[str, str], Fit] = {}
    dropped = []
    for f in old.fits:
        if f.corrected_by is None:
            continue
        b = before[f.block]
        if block_id := now.get((b.kind, b.segment, b.text)):
            kept[block_id, f.activity] = f.model_copy(update={"block": block_id})
        else:
            dropped.append(DroppedCorrection(kind=b.kind, segment=b.segment, activity=f.activity, answer=f.answer, note=f.note, corrected_by=f.corrected_by))
    return [kept.get((f.block, f.activity), f) for f in fits], dropped
