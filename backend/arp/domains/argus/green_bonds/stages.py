"""Whether avoided CO2 has happened: how much of a counted figure is realised, modelled for running projects, or expected (rule 8).

Avoided CO2 is always calculated against a baseline, so the question is whether the quantity behind it is real. A statement of the
field `impact_stage` answers it for one figure, whose ref is its category, with the page that says so and why; a figure the report
splits itself has one statement for each part, with its per cent. Without a statement the answer of the reading counts, and
without one the stage is open: ARP never assumes that something has happened. No stage changes what a figure counts for."""

from __future__ import annotations

from arp.domains.argus.green_bonds.model import Figure, ImpactStage, Pool, StagePart

FIELD = "impact_stage"
STAGES: tuple[ImpactStage, ...] = ("realised", "modelled", "expected", "open")
STAGE_OF_READING: dict[str | None, ImpactStage] = {"measured": "realised", "modelled": "modelled", "expected": "expected"}
NOT_STATED, MIXED = "The report does not say it", "The report puts them together"


def stage_parts(figure: Figure, pool: Pool) -> list[StagePart]:
    """The stages of one figure; the parts make up all of it."""
    said = [f for f in pool.figures if f.field == FIELD and f.category == figure.ref and f.value_text in STAGES]
    if said:
        whole = sum(f.value or 100 for f in said)
        return [StagePart(stage=f.value_text, part=(f.value or 100) / whole, why=f.label, document=f.document, page=f.page, quote=f.quote) for f in said]
    stage = STAGE_OF_READING.get(figure.timing, "open")
    return [StagePart(stage=stage, part=1, why=MIXED if figure.timing == "mixed" else NOT_STATED if stage == "open" else None, document=figure.document, page=figure.page, quote=figure.quote)]
