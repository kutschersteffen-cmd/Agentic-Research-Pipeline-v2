"""The report for investors about one saved result, as one HTML file that needs nothing else.

It invents nothing. Every number is part of the saved result or follows from its saved inputs. Every reason names its rule in the
rulebook, and what a report says about an issuer's projects is quoted word for word with its page. The fixed texts of the page explain terms
and the method and hold no number of their own. Until an approver has released the result, each page is marked as a draft."""

from __future__ import annotations

import base64
from calendar import month_abbr
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from arp.domains.argus.green_bonds.calculation import not_counted
from arp.domains.argus.green_bonds.criteria import NO_IMPACT
from arp.domains.argus.green_bonds.estimate import (
    EstimateLine,
    Method,
    SavedEstimate,
    estimate_lines,
    kept_by_recalculated,
    reference_factor,
    through_steps,
)
from arp.domains.argus.green_bonds.model import BondResult, BondState, CalculationInput, Figure, Pool, Position
from arp.domains.argus.green_bonds.reading import CheckedCalculation
from arp.domains.argus.green_bonds.reference_factors import ELECTRICITY, LIFE_CYCLE
from arp.domains.argus.green_bonds.report_charts import money_flow, region_map, spread, stage_blocks, tiles, uses_map
from arp.domains.argus.green_bonds.rulebook import RULES, rule_of
from arp.domains.argus.green_bonds.shares import uses_of
from arp.domains.argus.green_bonds.sign_off import LEAST_CONFIRMED, taxonomy_of_list
from arp.domains.argus.green_bonds.statements import TOPICS, largest, measured_of, report_of, statements_of
from arp.domains.argus.green_bonds.workbook import GOALS, NAMES, STAGE_NAMES
from arp.domains.argus.projects.store import Invalid
from arp.reporting.house_style import _STYLE_DIR

SOURCES = Path(__file__).parent / "report_page"
FONTS = {("Geist", 400): "geist/Geist-400.ttf", ("Geist", 600): "geist/Geist-600.ttf", ("Geist Mono", 400): "geistmono/GeistMono-500.ttf"}
ISSUERS_SHOWN = 8
TILES = (("wide", 3.0), ("narrow", 0.8))  # a chart for wide pages and paper, and one for phones: kind, width to height
SPREADS = (("wide", 1000, 170), ("narrow", 340, 190))  # kind, width, height of a row

# State -> group on the page, name, what it means, number of the rule behind it
STATES: dict[BondState, tuple[str, str, str, int | None]] = {
    "counted": ("covers", "CO₂ figure counts", "The report covers the bond and gives a yearly figure for the financed part", 5),
    "not_usable": ("covers", "CO₂ figure cannot be used", "A figure exists, but a rule keeps it out of the total", None),
    "not_reported": ("covers", "No CO₂ figure", "The report covers the bond and gives no figure on avoided CO₂", 15),
    "other_goal": ("covers", "Another goal", "The money mainly serves another goal than climate", 16),
    "older_bond_only": ("older", "Earlier bonds only", "The issuer has reported on earlier bonds, but not on this one", 11),
    "not_accessible": ("closed", "Not accessible", "Nobody could open the report, so nothing is known about its content", None),
    "not_found": ("none", "None found", "The search found no report on the bond", None),
    "not_read": ("unread", "Not read yet", "Nobody has looked for a report on the bond yet", None),
}
GROUPS = {"covers": "Covers the bond", "older": "Earlier bonds only", "closed": "Not accessible", "none": "None found", "unread": "Not looked for yet"}
GIVEN = {
    "re_capacity": "renewable capacity", "re_generation": "renewable energy", "energy_savings": "energy saved", "absolute_emissions_t": "emissions of the projects", "certified_area_m2": "certified floor area",
    "homes_financed": "homes", "network_km": "length of networks", "land_hectares": "land area", "ev_financed": "electric vehicles", "material_recycled_t": "material recycled", "households_supplied": "households supplied",
    "waste_treated_t": "waste treated", "waste_avoided_t": "waste avoided", "passengers": "passengers", "water_saved_m3": "water saved", "people_served": "people served", "water_treated_m3": "water treated",
    "drinking_water_m3": "drinking water", "ghg_captured": "CO₂ captured", "ghg_avoided": "avoided CO₂", "other": "other figures"}
READER = "The reader of the report left the figure out, the data file gives the reason"
STEPS = {"operating": "Only what is in operation", "open_points": "Nothing with an open point", "reference": "The lower public reference", "life_cycle": "Less the plants’ own emissions", "rebound": "Less the rebound",
         "uncertainty": "Less a discount for uncertainty"}


def investor_report(saved: CheckedCalculation, inputs: dict, missing: list[str]) -> str:
    """`inputs`: what the result was saved with. `missing`: what nobody had confirmed when it was saved."""
    if not saved.result.estimates:
        raise Invalid("This result was saved before ARP kept the estimate with it. Save the result again.")
    if not saved.same_again:
        raise Invalid("Calculated again from its saved inputs this result differs, so ARP makes no report of it. Save the result again.")
    data = CalculationInput.model_validate(inputs)
    result, standard = saved.result, saved.result.estimates[0]
    bonds = [_bond_row(b, p, data, standard) for b, p in zip(result.bonds, data.positions, strict=True)]
    bonds.sort(key=lambda row: -row["bond"].market_value_eur)
    issuers = _issuers(result.bonds, standard)
    flow = money_flow(result.bonds, {s: g for s, (g, *_) in STATES.items()}, {s: name for s, (_, name, *_) in STATES.items()}, GROUPS)
    page = _page().get_template("report.html.j2")
    return page.render(
        saved=saved, result=result, total=result.totals["ghg_avoided"], standard=standard, estimates=result.estimates, missing=missing, bonds=bonds,
        states=_states(bonds), group_names=GROUPS, issuers=issuers[:ISSUERS_SHOWN], tiles=[(kind, tiles(issuers, ratio)) for kind, ratio in TILES], flow=flow,
        use_boxes=[(kind, uses_map(result.bonds, ratio)) for kind, ratio in TILES], regions=region_map([(r.name, r.share_of_volume) for r in result.regions], (SOURCES / "land.txt").read_text(encoding="utf-8")),
        spreads=[(kind, spread(result.bonds, standard, width, row)) for kind, width, row in SPREADS], stages=stage_blocks(result.stages, result.bonds, STAGE_NAMES, 10), taxonomy=_taxonomy(data), positions=_positions(data, bonds),
        measures={name: result.totals[m] for m, name in NAMES.items() if m != "ghg_avoided" and result.totals[m].bonds}, goals=_goals(result.goal_figures),
        enabled=sum(d.amount for d in result.derived if d.kind == "enabled"), steps=STEPS, life_cycle=LIFE_CYCLE, rules=RULES.values(), needed=LEAST_CONFIRMED,
        example=_example(data, standard.method), places=(places := _places(data, standard.method)), highest=max((max(p["used"], *(p["factors"] or (0,))) for p in places), default=1), css=(SOURCES / "report.css").read_text(encoding="utf-8"), fonts=_fonts())


@cache  # reading the page once is enough: it is part of the code
def _page() -> Environment:
    page = Environment(loader=FileSystemLoader(SOURCES), autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    page.filters |= {"n": lambda x, digits=0: f"{x:,.{digits}f}", "less": lambda x: f"−{x:,.0f}" if round(x) else "0", "pct": lambda x, digits=1: f"{100 * x:.{digits}f}\u00a0%", "month": _month, "day": _day, "use": _use, "short": lambda name: name if len(name) <= 26 else f"{name[:24].rstrip()}…", "zip_with": lambda names, values: list(zip(names, values, strict=True))}
    return page


def _fonts() -> list[dict[str, Any]]:
    return [{"family": family, "weight": weight, "data": base64.b64encode((_STYLE_DIR / "fonts" / file).read_bytes()).decode()} for (family, weight), file in FONTS.items()]


def _month(dated: str) -> str:
    year, month = dated.split("-")[:2]
    return f"{month_abbr[int(month)]} {year}"


def _day(dated: str) -> str:
    return f"{int(dated[8:10])} {_month(dated)}"


def _use(name: str) -> str:
    return {"Unallocated": "Not allocated yet", "Mixed": "Not split", "Other/Mixed": "Not split"}.get(name, name)


def _bond_row(bond: BondResult, position: Position, data: CalculationInput, standard: SavedEstimate) -> dict[str, Any]:
    group, name, _, _ = STATES[bond.state]
    link = report_of(position)
    pool = data.pools[bond.pool_id] if bond.pool_id else data.pools[link.pool_id] if link else None
    why, rule = _why(bond, position, data)
    counted = bond.measures.get("ghg_avoided")
    return {"bond": bond, "group": group, "co2": name if group == "covers" else None, "why": why, "rule": rule, "report": _report(pool, data.report_dates) if group in ("covers", "older") else None,
            "use": max(bond.uses, key=lambda u: bond.uses[u], default=None), "reported": counted.amount if counted else None, "estimate": standard.by_bond.get(bond.security_id) if counted else None}


def _report(pool: Pool | None, dates: dict[str, str]) -> dict[str, str | None] | None:
    """The document most figures of the pool come from, the one with the avoided CO2 first."""
    figures = [f for f in pool.figures if f.field == "ghg_avoided"] or pool.figures if pool else []
    if not figures:
        return None
    name = Counter(f.document for f in figures).most_common(1)[0][0]
    return {"date": dates.get(name), "url": next((_web(f) for f in figures if f.document == name), None)}


def _web(figure: Figure) -> str | None:
    """The address of the document, at the page of the figure; only the addresses of web pages become links."""
    address = (figure.document_url or "").split("#")[0]
    return f"{address}#page={figure.page}" if address.startswith(("https://", "http://")) else None


def _why(bond: BondResult, position: Position, data: CalculationInput) -> tuple[str, int | None]:
    """Why a bond has no counted figure, and the number of the rule that says so."""
    _, _, meaning, number = STATES[bond.state]
    pools = [data.pools[link.pool_id] for link in position.pools if link.relation == "covers"]
    if bond.state == "not_usable":
        reasons = Counter(why for p in pools for ref, why in not_counted(p, data.rules, data.eur_per_unit).items() if any(f.ref == ref and f.field == "ghg_avoided" for f in p.figures))
        if reasons:
            [(reason, _)] = reasons.most_common(1)
            return _reason(reason)
    if bond.state in ("not_reported", "other_goal"):
        given = [GIVEN.get(field, field.replace("_", " ")) for field in dict.fromkeys(f.field for p in pools for f in p.figures if f.field not in NO_IMPACT)]
        return f"The report gives {', '.join(given)}" if given else "The report gives the use of the money only", number
    return meaning, number


def _reason(why: str) -> tuple[str, int | None]:
    """A reason in the words of the rulebook. What a reader wrote in their own words is no text for investors."""
    rule = rule_of(why)
    return (why.rstrip("."), rule.number) if rule else (READER, None)


def _states(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The states that occur, each with its bonds and its part of the portfolio."""
    found = []
    for state, (group, name, meaning, rule) in STATES.items():
        if of_state := [r for r in rows if r["bond"].state == state]:
            found.append({"state": state, "group": group, "name": name, "meaning": meaning, "rule": rule, "rows": of_state, "share": sum(r["bond"].share_of_volume for r in of_state)})
    return found


def _issuers(bonds: list[BondResult], standard: SavedEstimate) -> list[tuple[str, float, float]]:
    """Issuer, reported tonnes and estimate, the most reported tonnes first."""
    sums: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for b in (b for b in bonds if "ghg_avoided" in b.measures):
        sums[b.issuer or b.name][0] += b.measures["ghg_avoided"].amount
        sums[b.issuer or b.name][1] += standard.by_bond.get(b.security_id, 0)
    return sorted(((name, reported, estimate) for name, (reported, estimate) in sums.items()), key=lambda i: -i[1])


def _goals(figures: list) -> list[tuple[str, float, int]]:
    """Measure, amount and bonds; averages and upper limits are left out, they are in the Excel file."""
    counted = [f for f in figures if f.kind == "counted"]
    return [(name, sum(f.amount for f in of_measure), len({f.security_id for f in of_measure})) for m, name in GOALS.items() if (of_measure := [f for f in counted if f.measure == m])]


def _taxonomy(data: CalculationInput) -> dict[str, float]:
    share = {p.security_id: p.market_value_eur / data.volume_eur for p in data.positions}
    profiles = taxonomy_of_list(data)
    return {part: sum(share[bond] * getattr(profile.ratio, part) for bond, profile in profiles.items()) for part in ("climate", "claimed", "aligned", "enabling")}


def _positions(data: CalculationInput, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The largest positions with what their report says: the split of the money, its figures, and sentences word for word."""
    by_bond, found = {r["bond"].security_id: r for r in rows}, []
    for position in largest(data):
        link = report_of(position)
        pool = data.pools[link.pool_id] if link else None
        said: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for f in statements_of(pool) if pool else []:
            said[TOPICS[f.category or ""]].append({"text": f.quote, "page": f.page, "url": _web(f), "seen": bool(f.confirmed_by)})
        uses = sorted(uses_of(pool).items(), key=lambda u: -u[1]) if pool else []
        found.append({**by_bond[position.security_id], "uses": uses, "figures": [_shown(f) for f in measured_of(pool, data)] if pool else [], "said": dict(said)})
    return found


def _shown(f: Figure) -> dict[str, Any]:
    return {"name": f.label or f.category or GIVEN[f.field], "measure": GIVEN[f.field], "value": f.value, "unit": f.unit, "page": f.page, "url": _web(f)}


def _recalculated(data: CalculationInput) -> list[EstimateLine]:
    return [line for line in estimate_lines(data) if line.kind == "electricity" and line.mwh and line.stage != "expected" and not line.open_point]


def _example(data: CalculationInput, method: Method) -> dict[str, Any] | None:
    """The recalculated figure that adds most to the estimate, step by step."""
    lines = _recalculated(data)
    if not lines:
        return None
    kept = kept_by_recalculated(estimate_lines(data), method)
    line = max(lines, key=lambda x: through_steps(x, method, kept)[-1])
    after = dict(zip(STEPS, through_steps(line, method, kept), strict=True))
    return {"line": line, "after": after, "stated": 1000 * line.reported / (line.mwh or 1), "reference": reference_factor(line.places, method), "places": line.places}


def _places(data: CalculationInput, method: Method) -> list[dict[str, Any]]:
    """The countries whose power the estimate values again, with both public factors."""
    output: dict[str, float] = defaultdict(float)
    for line in _recalculated(data):
        for place, part in line.places.items():
            output[place] += part * (line.mwh or 0)
    return [{"place": place, "mwh": mwh, "factors": ELECTRICITY.get(place), "used": reference_factor({place: 1.0}, method)} for place, mwh in sorted(output.items(), key=lambda p: -p[1])]
