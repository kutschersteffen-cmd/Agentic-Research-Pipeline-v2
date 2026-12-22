from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from arp.portfolio.climate.schemas import FIELD_CARBON_INTENSITY, FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2
from arp.portfolio.datapoint_mapping import resolve_observations
from arp.storage.postgres_portfolio_records import Observed, observation_history

_FIELDS = (FIELD_CARBON_INTENSITY, FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2)


@dataclass(frozen=True)
class ClimateFactors:
    """What the climate numbers of one issuer are made of; None where the data points are missing."""

    waci_tco2e_per_eur_m: float | None
    financed_tco2e_per_eur_m: float | None  # PCAF: (Scope 1 + 2) / EVIC, the tCO2e financed by EUR 1 m held
    simulated: bool  # a number it holds is simulated ESG data (`arp showcase load`), never to be shown as real


def number(obs: Observed | None) -> float | None:
    """The numeric value of a resolved observation; None for text, yes/no and nothing."""
    return float(obs.value) if obs is not None and isinstance(obs.value, (int, float)) and not isinstance(obs.value, bool) else None


def financed_per_eur_m(evic: float | None, *scopes: float | None) -> float | None:
    """PCAF: the tCO2e of `scopes` financed by EUR 1 m held; None when EVIC (EUR m) or a scope is missing."""
    return None if not evic or None in scopes else sum(scopes) / evic  # type: ignore[arg-type]


def climate_factors(session: Session, keys: list[str], as_of: str | None) -> dict[str, ClimateFactors]:
    """The factors of the issuers with universe `keys`, from `portfolio_observations` (the data `arp climate` reads);
    each (issuer, field) is resolved by the source cascade of `datapoint_mapping`. As in
    `metrics.compute_financed_emissions`, an issuer without EVIC, Scope 1 or Scope 2 has no financed-emissions factor."""
    history = observation_history(session, keys, _FIELDS)
    out = {}
    for key in keys:
        resolved = {f: resolve_observations(observations, as_of) for f, observations in history.get(key, {}).items()}
        evic, s1, s2 = (number(resolved.get(f)) for f in (FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2))
        per_eur_m = financed_per_eur_m(evic, s1, s2)
        waci = number(resolved.get(FIELD_CARBON_INTENSITY))
        used = ([FIELD_CARBON_INTENSITY] if waci is not None else []) + (
            [FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2] if per_eur_m is not None else [])
        simulated = any(resolved[f].source == "simulated" for f in used)
        out[key] = ClimateFactors(waci, per_eur_m, simulated)
    return out
