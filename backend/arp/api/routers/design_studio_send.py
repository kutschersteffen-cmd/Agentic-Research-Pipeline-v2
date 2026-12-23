"""Design Studio, send the companies of a filtered Portfolio analytics table on (spec design-studio-redesign, slice 6):
save them as a universe, or propose them to a StewardIQ programme. The companies arrive as registry UUIDs, or as
universe ids when the registry does not know them yet; the legacy stores name them by universe id, so each UUID is mapped
through `legacy_keys` and the ones with no match are `skipped`."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import current_user
from arp.api.deps import get_portfolio_store, settings_dep
from arp.api.routers.universe import save_universe
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub.public import legacy_keys
from arp.domains.stewardiq import public as stewardiq
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore, portfolio_directories

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])


class UniverseRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1)
    name: str = Field(min_length=1)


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
        keys = legacy_keys(session, company_ids)
    return {cid: found[0] for cid in company_ids if (found := sorted(k for k in keys.get(cid, {cid}) if k in known))}


@router.post("/universe", status_code=201, response_model=UniverseResponse)
def save_company_universe(
    req: UniverseRequest, settings: Settings = Depends(settings_dep), store: PostgresPortfolioStore = Depends(get_portfolio_store),
    _user: Principal = Depends(current_user),
) -> UniverseResponse:
    ids = list(dict.fromkeys(req.company_ids))
    companies = portfolio_directories(store)[1]
    mapped = _first_known(ids, companies, settings)
    if not mapped:
        raise HTTPException(422, "None of these companies has a universe id.")
    saved = save_universe(settings, [companies[mapped[i]] for i in ids if i in mapped], req.name)
    return UniverseResponse(path=saved["path"], company_count=saved["company_count"], skipped=[i for i in ids if i not in mapped])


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
