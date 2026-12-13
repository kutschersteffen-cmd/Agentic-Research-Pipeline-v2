"""Design Studio API (spec design-studio-redesign): theme frameworks, slice 2."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from arp.api.auth import Principal, current_user
from arp.api.deps import get_taxonomy_store, settings_dep
from arp.api.routers.extraction import list_presets, schemas_overview
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.domains.transition.framework_store import FrameworkStore
from arp.domains.transition.frameworks import (
    FrameworkCreate,
    FrameworkEdit,
    FrameworkList,
    FrameworkVersion,
)
from arp.storage.taxonomy_store import TaxonomyStore

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])


def frameworks_dep(settings: Settings = Depends(settings_dep)) -> FrameworkStore:
    store = FrameworkStore(settings.postgres_dsn)
    store.seed()
    return store


def _known_schemas(settings: Settings, taxonomies: TaxonomyStore) -> set[str]:
    overview = schemas_overview(SchemaRegistry(settings.postgres_dsn), taxonomies)
    return {row["schema_id"] for row in overview} | {row["preset_id"] for row in list_presets()}


@router.get("/frameworks", response_model=FrameworkList)
def list_frameworks(store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return {"frameworks": store.list_latest()}


@router.get("/frameworks/{framework_id}", response_model=FrameworkVersion)
def get_framework(framework_id: str, version: int | None = None, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return store.get(framework_id, version)


@router.post("/frameworks", status_code=201, response_model=FrameworkVersion)
def create_framework(req: FrameworkCreate, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user), taxonomies: TaxonomyStore = Depends(get_taxonomy_store)) -> dict:
    return store.create(req.sent(), user, lambda tid, ver: taxonomies.get(tid, ver) is not None)


@router.put("/frameworks/{framework_id}/versions/{version}", response_model=FrameworkVersion)
def edit_framework(framework_id: str, version: int, req: FrameworkEdit, store: FrameworkStore = Depends(frameworks_dep),
                   user: Principal = Depends(current_user), taxonomies: TaxonomyStore = Depends(get_taxonomy_store)) -> dict:
    patch = req.sent()
    return store.edit(framework_id, version, patch, user, lambda tid, ver: taxonomies.get(tid, ver) is not None)


@router.post("/frameworks/{framework_id}/versions", status_code=201, response_model=FrameworkVersion)
def new_framework_version(framework_id: str, store: FrameworkStore = Depends(frameworks_dep),
                          user: Principal = Depends(current_user)) -> dict:
    return store.new_version(framework_id, user)


@router.post("/frameworks/{framework_id}/versions/{version}/submit", response_model=FrameworkVersion)
def submit_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                           user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep),
                           taxonomies: TaxonomyStore = Depends(get_taxonomy_store)) -> dict:
    return store.submit(framework_id, version, user, _known_schemas(settings, taxonomies))


@router.post("/frameworks/{framework_id}/versions/{version}/return", response_model=FrameworkVersion)
def return_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user)) -> dict:
    return store.send_back(framework_id, version, user)


@router.post("/frameworks/{framework_id}/versions/{version}/ratify", response_model=FrameworkVersion)
def ratify_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user)) -> dict:
    return store.ratify(framework_id, version, user)


@router.delete("/frameworks/{framework_id}/versions/{version}", status_code=204)
def delete_framework_version(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                             user: Principal = Depends(current_user)) -> Response:
    store.delete(framework_id, version, user)
    return Response(status_code=204)
