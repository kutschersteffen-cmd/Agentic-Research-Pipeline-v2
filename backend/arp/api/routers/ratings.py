"""Ratings API (spec rating-builder, slice 1): named, versioned scorecards over Argus fields. Reads need any
signed-in user, writes role `analyst` (router-level `authorize`), `.../ratify` role `approver`. Domain errors map to
their status in arp/api/main.py."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Response

from arp.api.auth import Principal, current_user, require_role
from arp.domains.transition import public as transition

router = APIRouter(prefix="/api/ratings", tags=["ratings"])
ratings = transition.ratings
approver = require_role("approver")


@router.get("/fields")
def list_fields() -> list[dict]:
    return ratings.fields()


@router.post("/preview")
def preview(body: dict = Body(...)) -> dict:
    return ratings.preview(body)


@router.post("", status_code=201)
def create(body: dict = Body(...), user: Principal = Depends(current_user)) -> dict:
    return ratings.create(body, user.user_id)


@router.get("")
def list_ratings() -> list[dict]:
    return ratings.list_ratings()


@router.get("/{rating_id}")
def get(rating_id: str) -> dict:
    return ratings.get(rating_id)


@router.post("/{rating_id}/versions", status_code=201)
def new_version(rating_id: str, body: dict | None = Body(None), user: Principal = Depends(current_user)) -> dict:
    return ratings.new_version(rating_id, body, user.user_id)


@router.put("/{rating_id}/versions/{version}")
def update_version(rating_id: str, version: int, body: dict = Body(...), user: Principal = Depends(current_user)) -> dict:
    return ratings.update_version(rating_id, version, body, user.user_id)


@router.post("/{rating_id}/versions/{version}/ratify")
def ratify(rating_id: str, version: int, user: Principal = Depends(approver)) -> dict:
    return ratings.ratify(rating_id, version, user.user_id)


@router.get("/{rating_id}/versions/{version}/results")
def results(rating_id: str, version: int) -> dict:
    return ratings.results(rating_id, version)


@router.get("/{rating_id}/versions/{version}/results.csv")
def results_csv(rating_id: str, version: int) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{rating_id}-v{version}.csv"'}
    return Response(ratings.results_csv(rating_id, version), media_type="text/csv", headers=headers)
