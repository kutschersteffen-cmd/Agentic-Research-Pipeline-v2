"""Design Studio, send the companies of a filtered Portfolio analytics table on (spec design-studio-redesign, slice 6):
save them as a universe, or propose them to a StewardIQ programme. The companies arrive as registry ids or
older ids of theirs; each is looked up under every id of its company, and the ones with no match are `skipped`, except those whose name the caller gives (`names`): a theme's
companies are not always in the portfolio data, and a saved universe keeps them with their own id and name. A saved company also carries the ISIN, LEI and CIK the company register
holds, so a universe can go straight into Argus; where the register holds none the field stays empty."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import current_user
from arp.api.deps import get_portfolio_store, settings_dep
from arp.api.routers.universe import save_universe
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.companies import registry_ids
from arp.db.company_universe import with_registry_ids
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub.public import legacy_keys
from arp.domains.stewardiq import public as stewardiq
from arp.schemas.common import CompanyRef
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore, as_run_companies, portfolio_directories

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])


class UniverseRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1)
    name: str = Field(min_length=1)
    names: dict[str, str] = Field(
        default_factory=dict,
        description="The name of a company by the id sent. A company the portfolio data does not know is kept with its own id and this name; without a name it is skipped.",
    )


class UniverseResponse(BaseModel):
    path: str
    company_count: int
    skipped: list[str]


class HandoffRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1)
    programme_id: str | None = None
    programme_name: str | None = None


class HandoffResponse(BaseModel):
    programme_id: str
    programme_name: str
    added: list[str]
    already: list[str]
    skipped: list[str]


def _first_known(company_ids: list[str], known, settings: Settings) -> dict[str, str]:
    """company id -> the first (sorted) universe id that names it and is in `known`; ids with none are left out."""
    with transaction(require_dsn(settings)) as session:
        registry = {given: str(found) for given, found in registry_ids(session, company_ids).items()}
        keys = legacy_keys(session, list(registry.values()))
    return {cid: found[0] for cid in company_ids if (found := sorted(k for k in {cid} | keys.get(registry.get(cid, cid), set()) if k in known))}


@router.post("/universe", status_code=201, response_model=UniverseResponse)
def save_company_universe(
    req: UniverseRequest, settings: Settings = Depends(settings_dep), store: PostgresPortfolioStore = Depends(get_portfolio_store),
    _user: Principal = Depends(current_user),
) -> UniverseResponse:
    ids = list(dict.fromkeys(req.company_ids))
    companies = portfolio_directories(store)[1]
    mapped = _first_known(ids, companies, settings)
    kept = [i for i in ids if i in mapped or req.names.get(i, "").strip()]
    if not kept:
        raise HTTPException(422, "None of these companies has a universe id.")
    held = dict(zip(mapped, as_run_companies(store, [companies[key] for key in mapped.values()]), strict=True))
    chosen = [held.get(i) or _own(i, req.names[i].strip()) for i in kept]
    with transaction(require_dsn(settings)) as session:
        chosen = with_registry_ids(session, chosen)  # ISIN, LEI and CIK the register holds; what it does not hold stays empty
    saved = save_universe(settings, chosen, req.name)
    return UniverseResponse(path=saved["path"], company_count=saved["company_count"], skipped=[i for i in ids if i not in kept])


def _own(company_id: str, name: str) -> CompanyRef:
    """A company the portfolio data does not know, as the caller named it; an id that is a registry UUID stays the registry id too."""
    try:
        entity = uuid.UUID(company_id)
    except ValueError:
        entity = None
    return CompanyRef(company_id=company_id, entity_id=entity, name=name)


def _programme_of(req: HandoffRequest, log) -> dict | None:
    """The programme asked for: by id (404 when unknown) or by name ignoring case; None for a new name."""
    programmes = log.programmes()
    if req.programme_id is not None:
        found = next((p for p in programmes if p["programme_id"] == req.programme_id), None)
        if found is None:
            raise HTTPException(404, f"unknown programme {req.programme_id}")
        return found
    name = (req.programme_name or "").strip()
    if not name:
        raise HTTPException(422, "Give programme_id or programme_name.")
    return next((p for p in programmes if p["name"].lower() == name.lower()), None)


@router.post("/handoff", status_code=201, response_model=HandoffResponse)
def propose_to_programme(
    req: HandoffRequest, settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user),
) -> HandoffResponse:
    log = stewardiq.ProgrammeLog(settings.postgres_dsn)
    programme = _programme_of(req, log)
    ids = list(dict.fromkeys(req.company_ids))
    names = {i["issuer_id"]: i["name"] for i in stewardiq.load_sample()["issuers"]}
    mapped = _first_known(ids, names, settings)
    if not mapped:
        raise HTTPException(422, "None of these companies is in the house universe.")
    issuers = list(dict.fromkeys(mapped.values()))
    try:
        if programme is None:
            programme = log.create(req.programme_name or "", user.name)
        before = {m["issuer_id"]: m["status"] for m in log.programme(programme["programme_id"])["members"]}
        log.change(programme["programme_id"], names, issuers, [], [], None, user.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    held = [i for i in issuers if before.get(i) in ("proposed", "confirmed")]
    return HandoffResponse(programme_id=programme["programme_id"], programme_name=programme["name"],
                           added=[i for i in issuers if i not in held], already=held, skipped=[i for i in ids if i not in mapped])
