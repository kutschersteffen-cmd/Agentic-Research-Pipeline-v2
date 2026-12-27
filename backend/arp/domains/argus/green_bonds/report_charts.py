"""Where the marks of the investor report's charts stand. Only places are worked out here: every size is a value of the saved
result, and the same result always gives the same picture. The template draws them."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from arp.domains.argus.green_bonds.estimate import SavedEstimate
from arp.domains.argus.green_bonds.model import BondResult

# The flow of the money

NODE, GAP, TOP = 12, 14, 26  # width of a node, space between two nodes, height of the column headings
USES_SHOWN = 6
NO_SPLIT, MORE_USES = "No split in the report", "Further uses"


@dataclass
class Node:
    key: str
    name: str
    share: float  # of the portfolio
    x: float = 0
    y: float = 0
    height: float = 0
    used_in: float = 0  # part of the height that the flows drawn so far already take, on each side
    used_out: float = 0


@dataclass
class Flow:
    kind: str
    path: str
    source: str
    target: str
    share: float


@dataclass
class MoneyFlow:
    width: float
    height: float
    nodes: list[Node] = field(default_factory=list)
    flows: list[Flow] = field(default_factory=list)


def money_flow(bonds: list[BondResult], group_of: dict[str, str], state_names: dict[str, str], group_names: dict[str, str], width: float = 1000, height: float = 340) -> MoneyFlow:
    """The portfolio -> is there a report -> can its CO2 figure be used -> what the money finances, each as a share of the portfolio."""
    groups: dict[str, float] = defaultdict(float)
    states: dict[str, float] = defaultdict(float)
    uses: dict[tuple[str, str], float] = defaultdict(float)
    for b in bonds:
        groups[group_of[b.state]] += b.share_of_volume
        if group_of[b.state] == "covers":
            states[b.state] += b.share_of_volume
            for use, part in b.uses.items():
                uses[b.state, use] += part * b.share_of_volume
            uses[b.state, NO_SPLIT] += max(1 - sum(b.uses.values()), 0) * b.share_of_volume
    groups["cash"] = max(1 - sum(groups.values()), 0)
    named = [*_largest_uses(uses), NO_SPLIT]
    ends: dict[str, float] = defaultdict(float)
    for (_, use), share in uses.items():
        ends[use if use in named else MORE_USES] += share
    columns = [[Node("all", "Portfolio", 1)], [Node(k, name, groups[k]) for k, name in {**group_names, "cash": "Cash and other assets"}.items() if groups[k] > 0],
               [Node(k, name, states[k]) for k, name in state_names.items() if states.get(k)], [Node(u, u, ends[u]) for u in [*named[:-1], MORE_USES, NO_SPLIT] if ends.get(u, 0) > 0.0005]]
    chart = MoneyFlow(width, height, [n for column in columns for n in column])
    _place(columns, width, height)
    whole, by_group, by_state, by_use = ({n.key: n for n in column} for column in columns)
    for key, node in by_group.items():
        _flow(chart, whole["all"], node, node.share, key if key != "covers" else "counted")
    for key, node in by_state.items():
        _flow(chart, by_group["covers"], node, node.share, key)
    for use, node in by_use.items():
        for state, source in by_state.items():
            _flow(chart, source, node, sum(s for (of, u), s in uses.items() if of == state and (u if u in named else MORE_USES) == use), state)
    return chart


def _largest_uses(uses: dict[tuple[str, str], float]) -> list[str]:
    total: dict[str, float] = defaultdict(float)
    for (_, use), share in uses.items():
        total[use] += share
    ranked = sorted((u for u in total if u != NO_SPLIT), key=lambda u: -total[u])
    return ranked[:USES_SHOWN]


def _place(columns: list[list[Node]], width: float, height: float) -> None:
    fits = ((height - TOP - (len(c) - 1) * GAP) / sum(n.share for n in c) for c in columns if c)
    scale = min(fits)  # all columns share one scale, so equal heights are equal shares
    for column, x in zip(columns, (0, 0.2, 0.46, 0.76), strict=True):
        y = float(TOP)
        for node in column:
            node.x, node.y, node.height = x * width, y, node.share * scale
            y += node.height + GAP


def _flow(chart: MoneyFlow, source: Node, target: Node, share: float, kind: str) -> None:
    if share <= 0.0005:
        return
    thick = share / source.share * source.height
    x0, x1, y0, y1 = source.x + NODE, target.x, source.y + source.used_out, target.y + target.used_in
    mid = (x0 + x1) / 2
    source.used_out += thick
    target.used_in += thick
    path = f"M{x0:.1f} {y0:.1f}C{mid:.1f} {y0:.1f} {mid:.1f} {y1:.1f} {x1:.1f} {y1:.1f}V{y1 + thick:.1f}C{mid:.1f} {y1 + thick:.1f} {mid:.1f} {y0 + thick:.1f} {x0:.1f} {y0 + thick:.1f}Z"
    chart.flows.append(Flow(kind, path, source.name, target.name, share))


# Tiles: the area is the value


@dataclass
class Tile:
    name: str
    value: float
    inner: float  # the estimate as a part of the value
    left: float  # this and the three below in per cent of the chart
    top: float
    width: float
    height: float


def tiles(rows: list[tuple[str, float, float]], ratio: float) -> list[Tile]:
    """Name, value and estimate of each row, largest first, as boxes that are as square as possible. `ratio`: width to height."""
    rows = [r for r in rows if r[1] > 0]
    total = sum(value for _, value, _ in rows)
    x, y, width, height = 0.0, 0.0, 100 * ratio, 100.0
    areas, found, at = [value * width * height / total for _, value, _ in rows], [], 0
    while at < len(rows):
        side, taken = min(width, height), 1
        while at + taken < len(rows) and _longest(areas[at:at + taken + 1], side) <= _longest(areas[at:at + taken], side):
            taken += 1
        depth, along = sum(areas[at:at + taken]) / side, 0.0
        for (name, value, estimate), area in zip(rows[at:at + taken], areas[at:at + taken], strict=True):
            box = (x, y + along, depth, area / depth) if width >= height else (x + along, y, area / depth, depth)
            found.append(Tile(name, value, estimate / value, box[0] / ratio, box[1], box[2] / ratio, box[3]))
            along += area / depth
        x, y, width, height = (x + depth, y, width - depth, height) if width >= height else (x, y + depth, width, height - depth)
        at += taken
    return found


def _longest(areas: list[float], side: float) -> float:
    """The worst ratio of the long to the short side when these areas share one strip."""
    total = sum(areas)
    return max(max(r, 1 / r) for r in (a * side * side / (total * total) for a in areas))


# One dot for each bond


@dataclass
class Dot:
    name: str
    x: float
    y: float
    r: float
    value: float


@dataclass
class Swarm:
    dots: list[Dot]
    zero: int  # bonds of which nothing is left; the axis has no place for them


@dataclass
class Spread:
    width: float
    row: float  # height of each of the two rows
    ticks: list[tuple[float, str]]
    reported: Swarm
    estimate: Swarm


SMALLEST = 0.5  # radius of the largest dot at which ARP gives up
FIRST, LAST = -1, 4  # the axis runs from 0.1 to 10,000 t


def spread(bonds: list[BondResult], standard: SavedEstimate, width: float, row: float) -> Spread:
    """Tonnes for each EUR 1 million held, bond by bond, as reported and as estimated. The area of a dot is the size of the holding."""
    counted = sorted((b for b in bonds if "ghg_avoided" in b.measures and b.market_value_eur > 0), key=lambda b: (-b.market_value_eur, b.security_id))
    ticks = [(_at(10.0**e, width), f"{10.0**e:,.{1 if e < 0 else 0}f}") for e in range(FIRST, LAST + 1)]
    largest = min(row / 9, width / 34)
    while True:  # both rows share one size of dots, the largest at which none covers another
        reported = _swarm(counted, {b.security_id: b.measures["ghg_avoided"].amount for b in counted}, width, row, largest)
        estimate = _swarm(counted, standard.by_bond, width, row, largest)
        if (reported and estimate) or largest < SMALLEST:
            return Spread(width, row, ticks, reported or Swarm([], len(counted)), estimate or Swarm([], len(counted)))
        largest *= 0.9


def _swarm(bonds: list[BondResult], tonnes: dict[str, float], width: float, row: float, largest: float) -> Swarm | None:
    """The dots of one row; None when they do not fit beside each other."""
    dots: list[Dot] = []
    for b in bonds:  # the largest holding first
        value, r = tonnes.get(b.security_id, 0) / (b.market_value_eur / 1e6), largest * math.sqrt(b.market_value_eur / bonds[0].market_value_eur)
        if value > 0:
            x = min(max(_at(value, width), r), width - r)
            if (y := _free(dots, x, r, row)) is None:
                return None
            dots.append(Dot(b.name, x, y, r, value))
    return Swarm(dots, len(bonds) - len(dots))


def _at(value: float, width: float) -> float:
    return (math.log10(value) - FIRST) / (LAST - FIRST) * width


def _free(dots: list[Dot], x: float, r: float, row: float) -> float | None:
    """The height nearest to the middle of the row where the dot touches no other."""
    steps = (row / 2 + sign * step / 2 for step in range(int(row)) for sign in (1, -1))
    return next((y for y in steps if r <= y <= row - r and all((d.x - x) ** 2 + (d.y - y) ** 2 >= (d.r + r + 1) ** 2 for d in dots)), None)
