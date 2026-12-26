"""Whether a report says that its figures are only the financed part of the projects. A statement of the field `financed_part` holds
the passage, for one figure whose ref is its category or for every figure of the report. A figure that counts without one is marked;
the mark never changes a value."""

from __future__ import annotations

from arp.domains.argus.green_bonds.model import Figure, Pool

FIELD = "financed_part"


def share_open(figure: Figure, pool: Pool) -> bool:
    """The figure is taken as the financed part, and no passage of the report on file says so."""
    return figure.whole_project is False and not figure.financing_share and passage_of(figure, pool) is None


def passage_of(figure: Figure, pool: Pool) -> Figure | None:
    """Where the report says that the figure is the financed part."""
    return next((f for f in pool.figures if f.field == FIELD and f.category in (None, figure.ref)), None)
