"""Where the marks of the investor report's charts stand. Only places are worked out here: every size is a value of the saved
result, and the same result always gives the same picture. The template draws them."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from arp.domains.argus.green_bonds.estimate import SavedEstimate
from arp.domains.argus.green_bonds.model import BondResult, StageLine

# The flow of the money

NODE, GAP, TOP = 12, 14, 26  # width of a node, space between two nodes, height of the column headings
USES_SHOWN = 6
NO_SPLIT, MORE_USES = "Not stated or not confirmed", "Further uses"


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


# The uses of the money, each with the issuers behind it


@dataclass
class Use:
    box: Tile
    holdings: list[tuple[str, bool, Tile]]  # issuer, does the bond have a CO2 figure that counts, place inside the box


def uses_map(bonds: list[BondResult], ratio: float) -> list[Use]:
    """One box for each use, inside it one for each issuer. Every area is a share of the portfolio."""
    parts: dict[str, dict[tuple[str, bool], float]] = defaultdict(lambda: defaultdict(float))
    for b in bonds:
        for use, part in b.uses.items():
            parts[use][b.issuer or b.name, b.state == "counted"] += part * b.share_of_volume
    found = []
    for box in tiles(sorted(((use, share, share) for use, held in parts.items() if (share := sum(held.values())) > 0), key=lambda r: (-r[1], r[0])), ratio):
        held = sorted(((key, share) for key, share in parts[box.name].items() if share > 0), key=lambda r: (-r[1], r[0]))
        inside = tiles([(issuer, share, share) for (issuer, _), share in held], box.width * ratio / box.height)
        found.append(Use(box, [(issuer, counted, tile) for ((issuer, counted), _), tile in zip(held, inside, strict=True)]))
    return found


# How much of the avoided CO2 has happened, each stage with the issuers behind it


@dataclass
class Stage:
    key: str
    name: str
    amount: float
    share: float  # of the reported tonnes
    issuers: list[Tile]


def stage_blocks(lines: list[StageLine], bonds: list[BondResult], names: dict[str, str], ratio: float) -> list[Stage]:
    """One block for each stage, as wide as its part of the tonnes. `ratio`: width to height of all blocks together."""
    issuer_of = {b.security_id: b.issuer or b.name for b in bonds}
    tonnes: dict[str, dict[str, float]] = {key: defaultdict(float) for key in names}
    for line in lines:
        tonnes[line.stage][issuer_of[line.security_id]] += line.amount
    total = sum(line.amount for line in lines)
    found = []
    for key, name in names.items():
        if (amount := sum(tonnes[key].values())) > 0:
            issuers = sorted(((issuer, t, t) for issuer, t in tonnes[key].items()), key=lambda r: (-r[1], r[0]))
            found.append(Stage(key, name, amount, amount / total, tiles(issuers, ratio * amount / total)))
    return found


# The regions of the projects on a map. land.txt is a grid drawn from the land outlines of Natural Earth, which are in the public domain.

EAST, NORTH, STEP = -168, 76, 3  # the first character of land.txt, in degrees, and the distance to the next
MAP_WIDTH, MAP_HEIGHT, LARGEST = 351, 133, 17  # one unit is one degree; LARGEST is the radius for the largest share
REGIONS = {  # name in the reading schema -> middle of its circle (degrees east, north) and where its label stands
    "Developed Europe": (4, 48, "above"), "Emerging Europe": (31, 51, "right"), "North America": (-98, 41, "below"), "Latam & Caribbean": (-58, -12, "right"), "Africa": (20, 3, "right"),
    "Middle East": (46, 25, "right"), "Japan": (138, 37, "below"), "Asia (ex Japan)": (105, 27, "left"), "Australia": (134, -25, "left"), "New Zealand": (173, -41, "left")}


@dataclass
class Circle:
    name: str
    share: float
    x: float
    y: float
    r: float
    side: str


@dataclass
class RegionMap:
    width: float
    height: float
    land: str  # the path of the dots that draw the land
    circles: list[Circle]
    elsewhere: list[tuple[str, float]]  # what has no place on a map, such as money the report does not split


def region_map(regions: list[tuple[str, float]], land: str) -> RegionMap:
    """The area of a circle is the region's share. `land`: rows of characters, `#` where there is land."""
    dots = "".join(f"M{EAST + STEP * i + 170} {78 - NORTH + STEP * k}h0" for k, row in enumerate(land.splitlines()) for i, mark in enumerate(row) if mark == "#")
    most = max((share for name, share in regions if name in REGIONS), default=1)
    circles = [Circle(name, share, REGIONS[name][0] + 170, 78 - REGIONS[name][1], LARGEST * math.sqrt(share / most), REGIONS[name][2]) for name, share in regions if name in REGIONS and share > 0]
    return RegionMap(MAP_WIDTH, MAP_HEIGHT, dots, circles, [(name, share) for name, share in regions if name not in REGIONS])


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
