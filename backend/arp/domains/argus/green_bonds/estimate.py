"""A conservative estimate of the avoided CO2, beside the reported total and never mixed with it.

Issuers calculate avoided CO2 against baselines of their own choice. This estimate takes the figures that count in the reported
total and puts all of them through the same steps. A step can only lower a figure:

1. Only what is in operation.
2. Nothing with an open point.
3. Electricity against the lower of two published grid factors, savings against natural gas. Renewables without an output are
   lowered by the same part as the recalculated ones, which also covers step 4 for them.
4. Less the life-cycle emissions of the plant.
5. Less the rebound effect, for buildings and efficiency.
6. Less a discount for uncertainty.

Nothing is estimated from money alone: a bond without a figure keeps none."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.calculation import calculate, counted_figures, held_part
from arp.domains.argus.green_bonds.checks import doubts
from arp.domains.argus.green_bonds.figure_statements import COUNTRY
from arp.domains.argus.green_bonds.financed_share import share_open
from arp.domains.argus.green_bonds.model import CalculationInput, Figure, ImpactResult, ImpactStage, Pool
from arp.domains.argus.green_bonds.reference_factors import ELECTRICITY, LIFE_CYCLE, LIFE_CYCLE_UNKNOWN, SAVED_HEAT, UNKNOWN_PLACE
from arp.domains.argus.green_bonds.stages import stage_parts

Step = Literal["operating", "open_points", "reference", "life_cycle", "rebound", "uncertainty"]
STEPS: tuple[Step, ...] = ("operating", "open_points", "reference", "life_cycle", "rebound", "uncertainty")
Reference = Literal["reported", "combined_margin", "grid_average", "lower_of"]
Kind = Literal["electricity", "savings", "reported_only"]
KG_PER_TONNE = 1000
RENEWABLE_WORDS = ("renewable", "solar", "wind", "hydro", "photovoltaic")
SAVING_WORDS = ("building", "efficien", "mortgage", "real estate", "residential", "renovation", "insulation", "energy transition", "refurbish")


class Method(BaseModel):
    """The settings of the estimate. The defaults are the standard method; every one of them can be calibrated."""

    name: str = "Standard"
    reference: Reference = Field(default="lower_of", description="What a kWh of clean electricity replaces.")
    unknown_place: float = Field(default=UNKNOWN_PLACE, ge=0, description="g CO2e per kWh where the report names no country.")
    life_cycle: bool = Field(default=True, description="Whether the emissions of building and running the plant are taken off.")
    saved_heat: float = Field(default=SAVED_HEAT, ge=0, description="Highest g CO2e believed for a saved kWh.")
    rebound: float = Field(default=0.30, ge=0, le=1, description="Part of a saving that is used up again, for buildings and efficiency.")
    count_expected: bool = Field(default=False, description="Whether projects that do not run yet count.")
    count_open_points: bool = Field(default=False, description="Whether figures with an open point count.")
    # UNFCCC, CDM conservativeness factors (EB 36, Annex 12, Table 2); which band a figure falls in is ARP's own choice.
    measured: float = Field(default=0.94, ge=0, le=1, description="Recalculated from measured output: uncertainty of 10 to 30 %.")
    modelled: float = Field(default=0.89, ge=0, le=1, description="Recalculated from modelled or mixed output: 30 to 50 %.")
    not_recalculated: float = Field(default=0.82, ge=0, le=1, description="No output to recalculate from: 50 to 100 %.")
    unclear: float = Field(default=0.73, ge=0, le=1, description="No output, and the report leaves the stage open: more than 100 %.")


REPORTED = Method(name="As reported", reference="reported", life_cycle=False, saved_heat=1e9, rebound=0, count_expected=True, count_open_points=True,
                  measured=1, modelled=1, not_recalculated=1, unclear=1)

BANK = Method(name="Development-bank factors", reference="combined_margin", life_cycle=False, rebound=0, measured=1, modelled=1, not_recalculated=1, unclear=1)
STRICT = Method(name="Strict", unknown_place=100, rebound=0.70, measured=0.73, modelled=0.73, not_recalculated=0.73, unclear=0.73)
SAVED = (Method(), BANK, STRICT)  # saved with every result, the standard first


class EstimateLine(BaseModel):
    """One stage of one counted figure of one bond. Everything the steps need, so the same line can be put through any method."""

    security_id: str
    bond: str
    issuer: str | None
    pool_id: str
    ref: str
    label: str | None
    document: str
    page: int
    stage: ImpactStage
    kind: Kind
    reported: float = Field(description="Tonnes a year in the reported total.")
    mwh: float | None = Field(description="Electricity generated or energy saved that belongs to the held part.")
    output_ref: str | None = Field(default=None, description="The figure the MWh come from.")
    places: dict[str, float] = Field(description="Country -> part of the output; '?' where the report names none.")
    life_cycle: float
    open_point: str | None
    saving: bool = Field(description="Buildings and efficiency, where a rebound is likely.")
    renewable: bool = Field(description="Names renewable energy.")


class EstimateResult(BaseModel):
    method: Method
    reported: float
    estimate: float
    per_million: float
    taken_off: dict[Step, float]
    lines: list[tuple[EstimateLine, float]]


def _usable(energy: Figure) -> bool:
    """An amount of energy that can stand against a year of CO2: nobody left it out, and it is for one year."""
    return bool(energy.value) and not energy.left_out and energy.yearly is not False


def _energy(pool: Pool, figure: Figure) -> tuple[Kind, float | None, str | None]:
    """MWh per tonne reported and the ref of the output, where the report gives the output of the same projects."""
    for field, kind in (("re_generation", "electricity"), ("energy_savings", "savings")):
        same = next((f for f in pool.figures if f.field == field and _usable(f) and f.label == figure.label and f.year == figure.year), None)
        if same and bool(same.whole_project) == bool(figure.whole_project) and figure.value:
            return kind, _mwh(same) / figure.value, same.ref  # type: ignore[return-value]
    return "reported_only", None, None


def _shared_output(pool: Pool, figure: Figure, counted: list[Figure]) -> tuple[Kind, float | None, str | None]:
    """The output of several figures printed as one total: it belongs to them when it is about the same money."""
    for total in (f for f in pool.figures if f.field == "re_generation" and _usable(f) and f.allocated_amount and not f.whole_project):
        parts = [f for f in counted if f.allocated_amount and f.reference_amount == total.reference_amount]
        own = total.label in {f.label for f in counted}  # belongs to that one figure
        if not own and len(parts) > 1 and figure in parts and sum(f.allocated_amount or 0 for f in parts) == total.allocated_amount:
            return "electricity", _mwh(total) / sum(f.value or 0 for f in parts), total.ref
    return "reported_only", None, None


def _names(label: str | None, words: tuple[str, ...]) -> bool:
    return any(w in (label or "").lower() for w in words)


def _mwh(figure: Figure) -> float:
    unit = (figure.unit or "").lower()
    return (figure.value or 0) * (1_000_000 if "twh" in unit else 1000 if "gwh" in unit else 1)


def _places(pool: Pool, figure: Figure) -> dict[str, float]:
    said = [f for f in pool.figures if f.field == COUNTRY and f.category == figure.ref and f.value]
    named: dict[str, float] = defaultdict(float)
    for f in said:
        named[f.value_text if f.value_text in ELECTRICITY else "?"] += (f.value or 0) / 100
    named["?"] += max(0.0, 1 - sum(named.values()))
    return {place: part for place, part in named.items() if part > 1e-9}


def _life_cycle(label: str | None) -> float:
    """What stands in brackets only adds detail, such as "(incl. bioenergy)", and does not decide."""
    name = re.sub(r"\(.*?\)", "", label or "").lower()
    return max((grams for word, grams in LIFE_CYCLE.items() if word in name), default=LIFE_CYCLE_UNKNOWN)


def estimate_lines(data: CalculationInput) -> list[EstimateLine]:
    """What the estimate starts from: the figures of the reported total, with the output, the place and the open points."""
    result, positions, lines = calculate(data), {p.security_id: p for p in data.positions}, []
    for bond in (b for b in result.bonds if b.state == "counted" and b.pool_id):
        pool, held_eur = data.pools[bond.pool_id or ""], positions[bond.security_id].nominal * data.eur_per_unit[bond.currency]
        doubted = {f.label: why for f in pool.figures if (why := doubts(pool, data.eur_per_unit).get(f.ref))}
        counted = counted_figures(pool, "ghg_avoided", data)
        for f in counted:
            kind, mwh_per_tonne, output = _energy(pool, f)
            if kind == "reported_only":
                kind, mwh_per_tonne, output = _shared_output(pool, f, counted)
            open_point = doubted.get(f.label) or ("The report does not say which part of the project is financed" if share_open(f, pool) else None)
            for stage in stage_parts(f, pool):
                reported = held_part(f, pool, held_eur, data) * stage.part
                lines.append(EstimateLine(
                    security_id=bond.security_id, bond=bond.name, issuer=bond.issuer, pool_id=pool.pool_id, ref=f.ref, label=f.label, document=f.document,
                    page=f.page, stage=stage.stage, kind=kind, reported=reported, mwh=mwh_per_tonne and mwh_per_tonne * reported, output_ref=output,
                    places=_places(pool, f), life_cycle=_life_cycle(f.label), open_point=open_point,
                    saving=kind == "savings" or _names(f.label, SAVING_WORDS), renewable=_names(f.label, RENEWABLE_WORDS)))
    return lines


def reference_factor(places: dict[str, float], method: Method) -> float:
    """g CO2e that a kWh of clean electricity replaces in these places."""
    def of(place: str) -> float:
        if place not in ELECTRICITY:
            return method.unknown_place
        margin, average = ELECTRICITY[place]
        return {"combined_margin": margin, "grid_average": average}.get(method.reference, min(margin, average))
    return sum(part * of(place) for place, part in places.items())


def _against_reference(line: EstimateLine, tonnes: float, method: Method) -> float:
    if line.mwh is None or method.reference == "reported":
        return tonnes
    grams = reference_factor(line.places, method) if line.kind == "electricity" else method.saved_heat
    return min(tonnes, line.mwh * grams / KG_PER_TONNE)


def _own_emissions(line: EstimateLine, method: Method) -> float:
    return line.mwh * line.life_cycle / KG_PER_TONNE if method.life_cycle and line.kind == "electricity" and line.mwh else 0.0


def _admitted(line: EstimateLine, method: Method) -> tuple[float, float]:
    operating = 0.0 if line.stage == "expected" and not method.count_expected else line.reported
    return operating, 0.0 if line.open_point and not method.count_open_points else operating


def kept_by_recalculated(lines: list[EstimateLine], method: Method) -> float:
    """The part of the reported tonnes that is left where electricity could be recalculated. Renewables that print no output
    are lowered by the same part: that nobody can check them must not make them look better."""
    before = after = 0.0
    for line in (x for x in lines if x.kind == "electricity"):
        _, clear = _admitted(line, method)
        before += clear
        after += max(0.0, _against_reference(line, clear, method) - _own_emissions(line, method)) if clear else 0.0
    return after / before if before else 1.0


def _certainty(line: EstimateLine, method: Method) -> float:
    if line.mwh is not None:
        return method.measured if line.stage == "realised" else method.modelled
    return method.unclear if line.stage == "open" else method.not_recalculated


def through_steps(line: EstimateLine, method: Method, kept_part: float) -> list[float]:
    """The tonnes left after each of STEPS."""
    operating, clear = _admitted(line, method)
    referenced = clear * kept_part if line.kind == "reported_only" and line.renewable else _against_reference(line, clear, method)
    net = max(0.0, referenced - _own_emissions(line, method))
    kept = net * (1 - method.rebound) if line.saving else net
    return [operating, clear, referenced, net, kept, kept * _certainty(line, method)]


def estimate(lines: list[EstimateLine], volume_eur: float, method: Method | None = None) -> EstimateResult:
    method = method or Method()
    taken_off: dict[Step, float] = dict.fromkeys(STEPS, 0.0)
    done, kept_part = [], kept_by_recalculated(lines, method)
    for line in lines:
        before = line.reported
        for step, after in zip(STEPS, through_steps(line, method, kept_part), strict=True):
            taken_off[step] += before - after
            before = after
        done.append((line, before))
    total = sum(tonnes for _, tonnes in done)
    return EstimateResult(method=method, reported=sum(line.reported for line in lines), estimate=total, per_million=total / volume_eur * 1e6,
                          taken_off=taken_off, lines=done)


class SavedEstimate(BaseModel):
    """An estimate as it is saved beside the reported total of a result."""

    method: Method
    amount: float = Field(description="Tonnes a year.")
    per_million: float
    taken_off: dict[Step, float] = Field(description="Tonnes each step takes off, in the order of the steps.")
    by_bond: dict[str, float] = Field(description="Bond -> tonnes a year, for the bonds with a counted figure.")


class FullResult(ImpactResult):
    """What is saved and released: the result with its estimates."""

    estimates: list[SavedEstimate] = Field(default=[], description="The standard method first. Empty for a result saved before there were estimates.")


def full_result(data: CalculationInput) -> FullResult:
    lines = estimate_lines(data)
    return FullResult(**calculate(data).model_dump(), estimates=[_to_save(estimate(lines, data.volume_eur, method)) for method in SAVED])


def _to_save(found: EstimateResult) -> SavedEstimate:
    by_bond: dict[str, float] = defaultdict(float)
    for line, tonnes in found.lines:
        by_bond[line.security_id] += tonnes
    return SavedEstimate(method=found.method, amount=found.estimate, per_million=found.per_million, taken_off=found.taken_off, by_bond=by_bond)
