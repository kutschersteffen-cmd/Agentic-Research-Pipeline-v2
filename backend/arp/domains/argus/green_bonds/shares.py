"""How the proceeds of a pool split over uses and regions, as parts of one."""

from __future__ import annotations

from collections import defaultdict

from arp.domains.argus.green_bonds.model import Figure, Pool

NOT_ALLOCATED = "Unallocated"


def _total(pool: Pool) -> float:
    return max((f.value or 0 for f in pool.figures if f.field == "pool_amount"), default=0)


def rejected_part(pool: Pool, field: str, parts: list[Figure]) -> float:
    """What a person took out of a split and is missing from it now, in the unit of the parts that are left. Where these still make up
    100 % or the pool's total, or regions the sum by use, the rejected one was a part too many and nothing is missing."""
    unit = parts[0].unit or "" if parts else ""
    rejected = pool.rejected.get(field, {}).get(unit, 0)
    whole = 100 if unit == "pct" else _total(pool) or (_used(pool) if field == "project_region" else 0)
    return min(rejected, max(whole - sum(f.value or 0 for f in parts), 0)) if whole else rejected


def _used(pool: Pool) -> float:
    """The allocated uses in money, with what a person took out of them."""
    uses = [f for f in pool.figures if f.field == "use_of_proceeds"]
    if not uses or uses[0].unit == "pct":
        return 0
    return sum(f.value or 0 for f in uses if f.category != NOT_ALLOCATED) + rejected_part(pool, "use_of_proceeds", uses)


def _whole_amount(pool: Pool, field: str, stated: float) -> float:
    """The amount the parts are taken of: the largest of their sum, the pool's total and, for regions, the sum by use."""
    total = _total(pool)
    if field == "use_of_proceeds":
        return max(stated, total)
    has_open_part = any(f.field == "use_of_proceeds" and f.category == NOT_ALLOCATED for f in pool.figures)
    return max(stated, _used(pool), 0 if has_open_part else total)


def _split(pool: Pool, field: str, name: str) -> dict[str, float]:
    parts = [f for f in pool.figures if f.field == field and f.value is not None and getattr(f, name)]
    if not parts:
        return {}
    stated = sum(f.value or 0 for f in parts) + rejected_part(pool, field, parts)
    whole = max(stated, 100) if parts[0].unit == "pct" else _whole_amount(pool, field, stated)
    if whole <= 0:
        return {}
    split: dict[str, float] = defaultdict(float)
    for f in parts:
        split[getattr(f, name)] += (f.value or 0) / whole
    return dict(split)


def uses_of(pool: Pool) -> dict[str, float]:
    """Use of proceeds -> part of the pool, with what is not allocated yet as its own part."""
    split = _split(pool, "use_of_proceeds", "category")
    if not split:
        return {}
    not_allocated = split.pop(NOT_ALLOCATED, 0) + 1 - pool.allocated_share
    uses = {name: part * pool.allocated_share for name, part in split.items()}
    return {**uses, NOT_ALLOCATED: not_allocated} if not_allocated > 0 else uses


def regions_of(pool: Pool, uses: dict[str, float]) -> dict[str, float]:
    """Region -> part of the pool. Only allocated proceeds have a region."""
    allocated = 1 - uses.get(NOT_ALLOCATED, 0)
    return {name: part * allocated for name, part in _split(pool, "project_region", "region").items()}
