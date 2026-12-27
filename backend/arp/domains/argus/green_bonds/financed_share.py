"""Whether a report says that its figures are only the financed part of the projects. A statement of the field `financed_part` holds
the passage, for one figure whose ref is its category or for every figure of the report. A figure that counts without one is marked;
the mark never changes a value."""

from __future__ import annotations

from arp.domains.argus.green_bonds.model import Figure, Pool

FIELD = "financed_part"


def share_open(figure: Figure, pool: Pool) -> bool:
    """The figure is taken as the financed part, and no passage of the report on file says so."""
    return figure.whole_project is False and not figure.financing_share and passage_of(figure, pool) is None


def said(figure: Figure, pool: Pool) -> str | None:
    """How ARP knows which part of the projects the figure stands for; None where the report leaves it open."""
    if figure.financing_share and figure.whole_project is not False:
        return f"ARP applies the share the report gives: {figure.financing_share:.1%}"
    if figure.whole_project:
        return "The report gives the whole projects"
    passage = passage_of(figure, pool)
    return f"Page {passage.page}: “{passage.quote}”" if passage else None


def passage_of(figure: Figure, pool: Pool) -> Figure | None:
    """Where the report says that the figure is the financed part."""
    return next((f for f in pool.figures if f.field == FIELD and f.category in (None, figure.ref)), None)
