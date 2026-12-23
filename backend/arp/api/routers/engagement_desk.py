"""The Engagement Desk (spec `engagement-desk`): the yearly engagement list. Reading needs a viewer and changing an
analyst, through the router-level `authorize`; amounts and which companies are held need `holdings_reader`."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator

from arp.api.auth import ROLE_RANK, Principal, current_user
from arp.api.deps import read_capped, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.desk import list_file, lists
from arp.domains.stewardiq.desk.campaigns import Actor
from arp.domains.stewardiq.desk.engagement_actions import OptionalText, Text
from arp.domains.stewardiq.desk.list_view import EngagementListOut, ListYear, held_today, list_view, registry_rows, years
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import ThemeId

router = APIRouter(prefix="/api/engagement/desk", tags=["engagement"])

Year = Annotated[int, Path(ge=2000, le=2100)]
Themes = Annotated[list[ThemeId], Field(min_length=1)]
Scope = Literal["list", "held"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ThemesOfCompany(BaseModel):
    themes: Themes
    individual_theme: OptionalText = None
    lead: OptionalText = None

    @model_validator(mode="after")
    def _each_theme_once(self) -> ThemesOfCompany:
        self.themes = list(dict.fromkeys(self.themes))
        return self


class AddCompany(ThemesOfCompany):
    company_uuid: str
    why: Text
    reason: Text | None = None  # for the history, when it is not `why`
    version: int


class EditCompany(ThemesOfCompany):
    reason: Text
    version: int


class ReasonOnly(BaseModel):
    reason: Text
    version: int


class LoadItem(ThemesOfCompany):
    company_uuid: str


class LoadList(BaseModel):
    entries: list[LoadItem]
    removed: list[str] = []
    file_name: Text
    version: int

    @model_validator(mode="after")
    def _each_company_once(self) -> LoadList:
        named = [item.company_uuid for item in self.entries] + self.removed
        if len(set(named)) != len(named):
            raise ValueError("A company is named twice.")
        return self


class DeskUser:
    """Who asks, and what of the list they may see and change."""

    def __init__(self, settings: Settings = Depends(settings_dep), principal: Principal = Depends(current_user)) -> None:
        self.dsn = require_dsn(settings)
        self.name = principal.name
        self.may_approve = ROLE_RANK[principal.role] >= ROLE_RANK["approver"]
        self.sees_holdings = "holdings_reader" in principal.roles
        self.actor = Actor(principal.user_id, principal.name, principal.role, principal.approves_own, self.sees_holdings)

    def held(self):
        return held_today(self.dsn) if self.sees_holdings else None

    def view(self, year: int, lst: lists.EngagementList, all_held: bool = False) -> EngagementListOut:
        return list_view(self.dsn, year, lst, self.held(), all_held)

    def stored(self, year: int, scope: Scope) -> EngagementListOut:
        """The list, or with `held` every held company."""
        if scope == "held" and not self.sees_holdings:
            raise HTTPException(403, "Requires role 'holdings_reader'")
        return self.view(year, lists.EngagementLists(self.dsn).get(year), scope == "held")

    def change(self, year: int, version: int, apply) -> EngagementListOut:
        return self.view(year, lists.EngagementLists(self.dsn).change(year, version, apply))

    def known(self, companies: list[str]) -> dict[str, dict]:
        """The registry rows of these companies; 404 when one is unknown."""
        with transaction(self.dsn) as session:
            rows = registry_rows(session, companies)
        if missing := [c for c in companies if c not in rows]:
            raise HTTPException(404, f"Unknown company {missing[0]}")
        return rows


@router.get("/lists")
def list_years(user: DeskUser = Depends()) -> dict[Literal["years"], list[ListYear]]:
    return {"years": years(user.dsn)}


@router.get("/lists/{year}")
def get_list(year: Year, scope: Scope = "list", user: DeskUser = Depends()) -> EngagementListOut:
    return user.stored(year, scope)


@router.post("/lists/{year}/companies", status_code=201)
def add_company(year: Year, body: AddCompany, user: DeskUser = Depends()) -> EngagementListOut:
    user.known([body.company_uuid])
    entry = lists.Entry(**body.model_dump(exclude={"reason", "version"}))
    change = lists.Change(by=user.name, reason=body.reason or body.why)
    return user.change(year, body.version, lambda lst: lists.add(lst, entry, change))


@router.put("/lists/{year}/companies/{company_uuid}")
def edit_company(year: Year, company_uuid: str, body: EditCompany, user: DeskUser = Depends()) -> EngagementListOut:
    values = body.model_dump(exclude={"reason", "version"}, exclude_unset=True)
    change = lists.Change(by=user.name, reason=body.reason)
    return user.change(year, body.version, lambda lst: lists.edit(lst, company_uuid, values, change))


@router.post("/lists/{year}/companies/{company_uuid}/remove")
def remove_company(year: Year, company_uuid: str, body: ReasonOnly, user: DeskUser = Depends()) -> EngagementListOut:
    change = lists.Change(by=user.name, reason=body.reason)
    return user.change(year, body.version, lambda lst: lists.remove(lst, company_uuid, change))


@router.put("/lists/{year}/companies/{company_uuid}/not-engaged")
def set_not_engaged(year: Year, company_uuid: str, body: ReasonOnly, user: DeskUser = Depends()) -> EngagementListOut:
    change = lists.Change(by=user.name, reason=body.reason)
    return user.change(year, body.version, lambda lst: lists.set_not_engaged(lst, company_uuid, change))


@router.post("/lists/{year}/check")
async def check_list_file(
    year: Year, file: UploadFile = File(...), settings: Settings = Depends(settings_dep), user: DeskUser = Depends(),
) -> list_file.ListCheck:
    """What the file would change; nothing is stored."""
    data = await read_capped(file, settings)
    return await asyncio.to_thread(_check, year, data, file.filename or "", user)


def _check(year: int, data: bytes, file_name: str, user: DeskUser) -> list_file.ListCheck:
    rows = list_file.read_file(data, file_name)
    lst = lists.EngagementLists(user.dsn).get(year)
    with transaction(user.dsn) as session:
        matched = list_file.match(session, rows)
        listed = registry_rows(session, [e.company_uuid for e in lst.entries])
        themes = current_names(session)
    held = user.held()
    names = list_file.Names({company: row["name"] for company, row in listed.items()}, themes)
    return list_file.compare(rows, matched, lst, set(held.companies) if held else None, names)


@router.post("/lists/{year}/load")
def load_list(year: Year, body: LoadList, user: DeskUser = Depends()) -> EngagementListOut:
    user.known([item.company_uuid for item in body.entries])
    items = [lists.Entry(**item.model_dump()) for item in body.entries]
    change = lists.Change(by=user.name, reason=f"Loaded from {body.file_name}")
    return user.change(year, body.version, lambda lst: lists.load(lst, items, body.removed, change))


class RowsShown:
    """The filters of the page; a company is kept when it fits one value of every filter that is set."""

    def __init__(
        self, theme: list[str] = Query([]), lead: list[str] = Query([]), stage: list[str] = Query([]),
        sector: list[str] = Query([]), region: list[str] = Query([]), state: list[str] = Query([]),
    ) -> None:
        self._wanted = {"themes": theme, "lead": lead, "stage": stage, "sector": sector, "region": region, "state": state}

    def keeps(self, company: dict) -> bool:
        return all(not wanted or set(wanted) & _values(company[field]) for field, wanted in self._wanted.items())


def _values(value: list[str] | str | None) -> set[str]:
    return set(value) if isinstance(value, list) else {value or "none"}


@router.get("/lists/{year}/file", response_class=Response, responses={200: {"content": {XLSX: {}}}})
def get_list_file(year: Year, scope: Scope = "list", shown: RowsShown = Depends(), user: DeskUser = Depends()) -> Response:
    companies = [c.model_dump() for c in user.stored(year, scope).companies]
    with transaction(user.dsn) as session:
        themes = current_names(session)
    content = list_file.list_xlsx(year, [c for c in companies if shown.keeps(c)], user.sees_holdings, themes)
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="engagement-list-{year}.xlsx"'})
