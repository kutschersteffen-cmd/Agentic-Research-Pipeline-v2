from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from arp.api.auth import Principal, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db.session import transaction
from arp.domains.argus.involvement import collect as collection
from arp.domains.argus.involvement import history, review
from arp.domains.argus.involvement.export import workbook
from arp.domains.argus.involvement.model import Item
from arp.domains.argus.involvement.overview import InvolvementOverview, RulesPreview, overview, preview
from arp.domains.argus.involvement.rules import RulesChanged, RulesVersion, VerdictRules, newest_rules, save_rules
from arp.llm.factory import build_llm_client

router = APIRouter(prefix="/api/companies/{ref}/involvement", tags=["companies"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
rules_router = APIRouter(prefix="/api/involvement/rules", tags=["companies"])


class CollectStarted(BaseModel):
    collection: Literal["running"] = "running"


class ItemRejection(BaseModel):
    rejected: bool


class NewRules(VerdictRules):
    base_version: int


def _company_id(ref: str) -> UUID:
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
    if company_id is None:
        raise HTTPException(404, "Company not found")
    return company_id


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except (collection.CannotCollect, review.Refused, RulesChanged) as exc:
        raise HTTPException(409, str(exc)) from exc
    except review.NotThere as exc:
        raise HTTPException(404, str(exc)) from exc


def _target(ref: str, year: int | None, settings: Settings) -> tuple[str, UUID, int | None]:
    """Where a change goes: the evidence of `year`, or of the newest year that has some."""
    company_id = _company_id(ref)
    return settings.postgres_dsn, company_id, year or review.newest_year(settings.postgres_dsn, company_id)


@router.post("/collect", status_code=202)
def collect_involvement_evidence(
    ref: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst")),
) -> CollectStarted:
    """Starts collecting the evidence for what the company does and does not do, for its newest year with revenue by segment."""
    company_id = _company_id(ref)
    with _refusals(), collection.may_start(company_id, settings.postgres_dsn):
        build_llm_client(settings)  # a missing key answers 503 before a job exists
        collection.start(company_id, settings)
    return CollectStarted()


@router.get("")
def get_involvement(ref: str, year: int | None = None, settings: Settings = Depends(settings_dep)) -> InvolvementOverview:
    """Every activity with its proposed verdict and the evidence behind it; by default of the newest year with evidence."""
    return overview(settings.postgres_dsn, _company_id(ref), year)


@router.get("/export.xlsx", response_class=Response, responses={200: {"content": {XLSX: {}}}})
def export_involvement(ref: str, year: int | None = None, settings: Settings = Depends(settings_dep)) -> Response:
    """The verdicts, the evidence and the rules as an Excel file."""
    company, content = workbook(settings.postgres_dsn, _company_id(ref), year)
    name = quote(f"{company} controversial activities.xlsx")
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f"attachment; filename=\"controversial-activities.xlsx\"; filename*=UTF-8''{name}"})


@router.get("/collections")
def list_involvement_collections(ref: str, year: int | None = None, settings: Settings = Depends(settings_dep)) -> list[history.CollectionVersion]:
    """The current collection of the year and the ones it replaced, newest first; by default of the newest year with evidence."""
    return history.collections(*_target(ref, year, settings))


@router.get("/collections/{version}")
def get_involvement_collection(ref: str, version: int, year: int | None = None, settings: Settings = Depends(settings_dep)) -> history.StoredCollection:
    """One collection as it was, with its documents, passages, answers and items."""
    with _refusals():
        return history.one_collection(*_target(ref, year, settings), version)


@router.post("/items", status_code=201)
def add_involvement_item(
    ref: str, body: review.NewItem, year: int | None = None, settings: Settings = Depends(settings_dep),
    user: Principal = Depends(require_role("analyst")),
) -> Item:
    with _refusals():
        return review.add_item(*_target(ref, year, settings), body, user.name)


@router.put("/items/{item_id}", status_code=204)
def reject_involvement_item(
    ref: str, item_id: str, body: ItemRejection, year: int | None = None, settings: Settings = Depends(settings_dep),
    user: Principal = Depends(require_role("analyst")),
) -> None:
    """Rejects an item, or takes the rejection back. A rejected item no longer counts."""
    with _refusals():
        review.reject_item(*_target(ref, year, settings), item_id, body.rejected, user.name)


@router.put("/fits/{block}/{activity}", status_code=204)
def correct_involvement_fit(
    ref: str, block: str, activity: str, body: review.FitCorrection, year: int | None = None, settings: Settings = Depends(settings_dep),
    user: Principal = Depends(require_role("analyst")),
) -> None:
    """Replaces the model's answer whether the activity can be part of the block."""
    with _refusals():
        review.correct_fit(*_target(ref, year, settings), block, activity, body, user.name)


@router.post("/{activity}/confirm")
def confirm_involvement_verdict(
    ref: str, activity: str, body: review.SeenVerdict, year: int | None = None, settings: Settings = Depends(settings_dep),
    user: Principal = Depends(require_role("analyst")),
) -> review.VerdictConfirmation:
    with _refusals():
        return review.confirm(*_target(ref, year, settings), activity, body, user.name)


@rules_router.get("")
def get_involvement_rules(settings: Settings = Depends(settings_dep)) -> RulesVersion:
    return newest_rules(settings.postgres_dsn)


@rules_router.put("")
def save_involvement_rules(
    body: NewRules, settings: Settings = Depends(settings_dep), user: Principal = Depends(require_role("analyst")),
) -> RulesVersion:
    with _refusals():
        return save_rules(settings.postgres_dsn, body.base_version, body, user.name)


@rules_router.post("/preview")
def preview_involvement_rules(
    body: VerdictRules, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst")),
) -> RulesPreview:
    """How many verdicts of each kind there would be with these rules. Saves nothing."""
    return preview(settings.postgres_dsn, body)
