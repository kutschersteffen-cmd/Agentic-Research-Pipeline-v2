"""Saved studies and saved Extraction Profiles of Argus: save under a name, and use in another extraction."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_flow_store, settings_dep
from arp.api.routers.argus import ArgusFlowView, Viewer
from arp.argus.companies import add_companies
from arp.argus.flows import ArgusFlow, FlowStore
from arp.config import Settings
from arp.core.saved_name import Name
from arp.db.session import require_dsn
from arp.domains.argus.extraction_profiles import NameTaken, SavedProfile, SavedProfiles, use_profile, use_study

router = APIRouter(prefix="/api/argus", tags=["argus"])


class SaveProfile(BaseModel):
    name: Name
    replace: bool = False


class UseProfile(BaseModel):
    name: str


class UseStudy(BaseModel):
    flow_id: str


def saved_profiles(settings: Settings = Depends(settings_dep)) -> SavedProfiles:
    return SavedProfiles(require_dsn(settings))


def _open_flow(store: FlowStore, flow_id: str) -> ArgusFlow:
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    return flow


def _changeable(flow: ArgusFlow) -> None:
    if flow.run_id:
        raise HTTPException(409, "This extraction has started. Make a new one to use other settings.")
    if flow.project_id:
        raise HTTPException(409, "This extraction uses its project's schema and rules.")


@router.get("/extraction-profiles", dependencies=[Depends(current_user)])
def list_extraction_profiles(profiles: SavedProfiles = Depends(saved_profiles)) -> list[SavedProfile]:
    return profiles.list()


@router.post("/flows/{flow_id}/save-profile")
def save_extraction_profile(
    flow_id: str, req: SaveProfile, store: FlowStore = Depends(get_flow_store), profiles: SavedProfiles = Depends(saved_profiles),
    principal: Principal = Depends(require_role("analyst")),
) -> SavedProfile:
    """Saves the flow's schema, settings and rules under a name. A taken name is a 409 unless `replace` is set."""
    try:
        return profiles.save(req.name, _open_flow(store, flow_id), principal.name, replace=req.replace)
    except NameTaken:
        raise HTTPException(409, f'A profile named "{req.name}" exists.') from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/flows/{flow_id}/use-profile", dependencies=[Depends(require_role("analyst"))])
def use_extraction_profile(
    flow_id: str, req: UseProfile, store: FlowStore = Depends(get_flow_store), profiles: SavedProfiles = Depends(saved_profiles),
    view: Viewer = Depends(),
) -> ArgusFlowView:
    profile = profiles.get(req.name)
    if profile is None:
        raise HTTPException(404, "Profile not found")

    def apply(f: ArgusFlow) -> None:
        _changeable(f)
        use_profile(f, profile)

    return view(store.update(flow_id, apply))


@router.post("/flows/{flow_id}/use-study", dependencies=[Depends(require_role("analyst"))])
def use_saved_study(flow_id: str, req: UseStudy, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends()) -> ArgusFlowView:
    """Copies another extraction into this one: its companies (each once), year, documents, schema, settings and rules."""
    study = _open_flow(store, req.flow_id)

    def apply(f: ArgusFlow) -> None:
        _changeable(f)
        use_study(f, study)
        add_companies(f, study.companies)
        f.companies_confirmed = False

    return view(store.update(flow_id, apply))
