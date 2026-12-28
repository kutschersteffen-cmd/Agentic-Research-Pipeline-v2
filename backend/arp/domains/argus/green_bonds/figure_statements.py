"""The statements a report makes about one of its figures: how far it has happened, which part is financed, in which country. They
belong to the figure: its tonnes count as confirmed only when a person has seen the passages behind them as well."""

from __future__ import annotations

from arp.domains.argus.green_bonds.financed_share import FIELD as FINANCED_PART
from arp.domains.argus.green_bonds.model import Figure, Pool
from arp.domains.argus.green_bonds.stages import FIELD as STAGE

COUNTRY = "figure_country"  # the figure's ref in `category`, the country in `value_text`, the per cent in `value`


def about_figure(figure: Figure, pool: Pool) -> list[Figure]:
    return [f for f in pool.figures if (f.field in (STAGE, COUNTRY) and f.category == figure.ref) or (f.field == FINANCED_PART and f.category in (None, figure.ref))]
