from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import Text, cast, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import PortfolioObservationModel
from arp.portfolio.climate.schemas import FIELD_CARBON_INTENSITY, FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2
from arp.portfolio.datapoint_mapping import resolve_observations
from arp.schemas.portfolio import DataPointObservation

_FIELDS = (FIELD_CARBON_INTENSITY, FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2)


@dataclass(frozen=True)
class ClimateFactors:
    """What the climate numbers of one issuer are made of; None where the data points are missing."""

    waci_tco2e_per_eur_m: float | None
    financed_tco2e_per_eur_m: float | None  # PCAF: (Scope 1 + 2) / EVIC, the tCO2e financed by EUR 1 m held
    simulated: bool  # a number it holds is simulated ESG data (`arp showcase load`), never to be shown as real


def climate_factors(session: Session, keys: list[str], as_of: str | None) -> dict[str, ClimateFactors]:
    """The factors of the issuers with universe `keys`, from `portfolio_observations` (the data `arp climate` reads);
    each (issuer, field) is resolved by the source cascade of `datapoint_mapping`. As in
    `metrics.compute_financed_emissions`, an issuer without EVIC, Scope 1 or Scope 2 has no financed-emissions factor."""
    M = PortfolioObservationModel
    stmt = select(M.company_id, M.field_id, cast(M.payload, Text)).where(
        M.field_id.in_(_FIELDS), M.company_id.in_(keys)).order_by(M.id)
    history: dict[str, dict[str, list[DataPointObservation]]] = {f: defaultdict(list) for f in _FIELDS}
    for key, field_id, payload in session.execute(stmt):
        history[field_id][key].append(DataPointObservation.model_validate_json(payload))
    resolved = {f: {k: resolve_observations(obs, as_of) for k, obs in h.items()} for f, h in history.items()}

    def number(field_id: str, key: str) -> float | None:
        obs = resolved[field_id].get(key)
        return float(obs.value) if obs is not None and isinstance(obs.value, (int, float)) and not isinstance(obs.value, bool) else None

    out = {}
    for key in keys:
        evic, s1, s2 = (number(f, key) for f in (FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2))
        per_eur_m = (s1 + s2) / evic if evic and s1 is not None and s2 is not None else None
        waci = number(FIELD_CARBON_INTENSITY, key)
        used = ([FIELD_CARBON_INTENSITY] if waci is not None else []) + (
            [FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2] if per_eur_m is not None else [])
        simulated = any(resolved[f][key].source == "simulated" for f in used)
        out[key] = ClimateFactors(waci, per_eur_m, simulated)
    return out
