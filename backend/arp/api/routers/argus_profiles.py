"""Argus settings profiles: list, create, change, make default, delete (spec `argus-target-state`, slice 8)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from arp.api.auth import current_user, require_role
from arp.api.deps import settings_dep
from arp.argus.profiles import (
    DefaultProfile,
    Profile,
    ProfileCreate,
    ProfileExists,
    ProfileList,
    ProfileMissing,
    ProfileStore,
    ProfileUpdate,
    TemplateList,
    templates,
)
from arp.argus_bench.profile_test import ProfileTest, ProfileTestStore, ProfileTestView, start_thread
from arp.config import Settings
from arp.db.session import require_dsn

router = APIRouter(prefix="/api/argus/profiles", tags=["argus"])


def profile_store(settings: Settings = Depends(settings_dep)) -> ProfileStore:
    return ProfileStore(require_dsn(settings))


def profile_test_store(settings: Settings = Depends(settings_dep)) -> ProfileTestStore:
    return ProfileTestStore(require_dsn(settings))


@router.get("", dependencies=[Depends(current_user)])
def list_profiles(store: ProfileStore = Depends(profile_store)) -> ProfileList:
    return ProfileList(profiles=store.list())


@router.get("/templates", dependencies=[Depends(current_user)])
def list_templates() -> TemplateList:
    return templates()


@router.post("", status_code=201, dependencies=[Depends(require_role("analyst"))])
def create_profile(req: ProfileCreate, store: ProfileStore = Depends(profile_store)) -> Profile:
    try:
        return store.create(req.name, req.settings)
    except ProfileExists:
        raise HTTPException(409, "A profile with this name exists.") from None


@router.put("/{name}", dependencies=[Depends(require_role("analyst"))])
def update_profile(name: str, req: ProfileUpdate, store: ProfileStore = Depends(profile_store)) -> Profile:
    try:
        return store.update(name, req.settings)
    except ProfileMissing:
        raise HTTPException(404, "Profile not found") from None


@router.put("/{name}/default", status_code=204, dependencies=[Depends(require_role("analyst"))])
def make_default(name: str, store: ProfileStore = Depends(profile_store)) -> Response:
    try:
        store.make_default(name)
    except ProfileMissing:
        raise HTTPException(404, "Profile not found") from None
    return Response(status_code=204)


@router.delete("/{name}", status_code=204, dependencies=[Depends(require_role("analyst"))])
def delete_profile(
    name: str, store: ProfileStore = Depends(profile_store), tests: ProfileTestStore = Depends(profile_test_store),
) -> Response:
    try:
        store.delete(name)
        tests.delete(name)
    except ProfileMissing:
        raise HTTPException(404, "Profile not found") from None
    except DefaultProfile:
        raise HTTPException(409, "The default profile cannot be deleted. Make another profile the default first.") from None
    return Response(status_code=204)


@router.post("/{name}/test", status_code=202, dependencies=[Depends(require_role("analyst"))])
def start_profile_test(
    name: str, store: ProfileStore = Depends(profile_store), tests: ProfileTestStore = Depends(profile_test_store),
    settings: Settings = Depends(settings_dep),
) -> ProfileTest:
    """Measures the profile (the bench, with a stored parse) in the background; poll `GET .../test`."""
    profile = store.get(name)
    if profile is None:
        raise HTTPException(404, "Profile not found")
    test, started = tests.start(name)
    if store.get(name) is None:  # the profile was deleted between the check and the start: leave no test behind
        tests.delete(name)
        raise HTTPException(404, "Profile not found")
    if started:
        start_thread(name, profile.settings, test.started_at, settings)
    return test


@router.get("/{name}/test", dependencies=[Depends(current_user)])
def get_profile_test(
    name: str, store: ProfileStore = Depends(profile_store), tests: ProfileTestStore = Depends(profile_test_store),
) -> ProfileTestView:
    """The profile's last test next to the default profile's."""
    if store.get(name) is None:
        raise HTTPException(404, "Profile not found")
    return ProfileTestView(profile=tests.read(name), standard=tests.read(store.default().name))
