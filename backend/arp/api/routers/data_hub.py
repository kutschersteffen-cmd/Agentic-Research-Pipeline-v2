"""Data Hub (spec `data-hub`, slice 2): files collect in one new data state, which an approver releases."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile

from arp.api import data_hub_datasets
from arp.api.auth import ROLE_RANK, Principal, current_user, require_holdings_reader, require_role
from arp.api.deps import Limit, Offset, settings_dep
from arp.config import Settings
from arp.domains.argus.projects import datasets, store
from arp.domains.data_hub.states import accept, compare, loads, overview, pulls, released_values, steps, views
from arp.domains.data_hub.states.files import Upload
from arp.domains.data_hub.states.store import Person
from arp.domains.data_hub.states.tables import table_csv
from arp.holdings.intake import previous_month_end

router = APIRouter(prefix="/api/data-hub", tags=["data-hub"], dependencies=[Depends(require_holdings_reader)])
datasets_router = APIRouter(prefix="/api/data-hub/datasets", tags=["data-hub"])  # what companies report, no holdings
analyst, approver = Depends(require_role("analyst")), Depends(require_role("approver"))


User = Annotated[Principal, Depends(current_user)]
Config = Annotated[Settings, Depends(settings_dep)]


def _today() -> date:
    return datetime.now(UTC).date()


def _csv(content: str, name: str) -> Response:
    return Response(content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


def _upload(
    settings: Config, file: UploadFile = File(...), feed: views.FileFeed = Form(...), source_id: str | None = Form(None),
    as_of: str | None = Form(None), columns: str | None = Form(None, description='JSON: {"<header>": "<field>" or null}'),
) -> Upload:
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    return Upload(data, file.filename or "", feed, source_id or None, as_of or None, _chosen(columns))


def _chosen(columns: str | None) -> dict[str, str | None] | None:
    if not columns:
        return None
    try:
        chosen = json.loads(columns)
    except ValueError:
        chosen = None
    if not isinstance(chosen, dict) or not all(field is None or isinstance(field, str) for field in chosen.values()):
        raise HTTPException(422, "columns must be a JSON object: a field or null per header.")
    return chosen


@router.get("/state")
def get_overview(settings: Config) -> views.HubOverview:
    """The state in use, the new one, the one that waits, and what is open."""
    return overview.read_overview(settings, _today())


# --- loads ---


@router.post("/loads/check", dependencies=[analyst])
def check_file(settings: Config, upload: Upload = Depends(_upload)) -> views.LoadCheck:
    """What the file holds and what is wrong with it; nothing is stored."""
    return loads.check_file(settings.postgres_dsn, upload, _today())


@router.post("/loads", status_code=201, dependencies=[analyst])
def load_file(
    settings: Config, user: User, upload: Upload = Depends(_upload), replace: bool = Form(False), remember: bool = Form(False), keep_held: bool = Form(True),
) -> views.HubLoads:
    """Puts the file into the new state, one load per portfolio or index it holds. A Security Master file needs an approver."""
    if upload.feed == "security_master" and ROLE_RANK[user.role] < ROLE_RANK["approver"]:
        raise HTTPException(403, "Requires role 'approver' or higher")
    options = loads.LoadOptions(replace=replace, remember=remember, keep_held=keep_held)
    try:
        return views.HubLoads(loads=loads.load_file(settings.postgres_dsn, upload, options, Person.of(user), _today()))
    except loads.FileRejected as exc:
        raise HTTPException(422, {"message": str(exc), "errors": [e.model_dump() for e in exc.errors]}) from None


@router.get("/loads")
def list_loads(settings: Config, feed: views.FeedName | None = None, limit: Limit = 50, before: str | None = None) -> views.HubLoads:
    """Newest first; `before` is the `loaded_at` of the last row seen."""
    return views.HubLoads(loads=loads.list_loads(settings.postgres_dsn, feed, limit, before))


@router.get("/loads/{load_id}.csv", response_class=Response)
def export_load(load_id: str, settings: Config) -> Response:
    return _csv(loads.load_csv(settings.postgres_dsn, load_id), f"load-{load_id}")


@router.get("/loads/{load_id}")
def get_load(load_id: str, settings: Config) -> views.HubLoadDetail:
    return loads.read_load(settings.postgres_dsn, load_id)


@router.post("/loads/{load_id}/undo", dependencies=[analyst])
def undo_load(load_id: str, settings: Config) -> views.HubLoad:
    """Takes a load out of the new state."""
    return loads.undo_load(settings.postgres_dsn, load_id)


@router.post("/loads/{load_id}/jumps", dependencies=[analyst])
def decide_jump(load_id: str, body: views.JumpDecision, settings: Config) -> views.HubLoadDetail:
    """Keeps a value that changed a lot, or leaves it out."""
    return loads.decide_jump(settings.postgres_dsn, load_id, body)


@router.post("/feeds/esg/pull", status_code=201, dependencies=[analyst])
def pull_esg_data(user: User, settings: Config, month: str | None = None, provider: str = "default", replace: bool = False) -> views.HubLoads:
    """Fetches a month's ESG file (last month) into the new state."""
    if not settings.esg_api_base_url or not settings.esg_api_token:
        raise HTTPException(503, "ESG API is not configured (ARP_ESG_API_URL, ARP_ESG_API_TOKEN)")
    wanted = Upload(b"", "", "esg", provider, month or previous_month_end(_today())[:7])
    return views.HubLoads(loads=pulls.pull_esg(settings, wanted, Person.of(user), replace=replace))


@router.post("/feeds/datasets/take", status_code=201, dependencies=[analyst])
def take_dataset(body: views.TakeDataset, user: User, settings: Config) -> views.HubLoads:
    """Takes in a dataset version an Argus project handed over earlier."""
    project, dataset = store.get_project(body.project_id), datasets.get_dataset(body.project_id, body.version, settings)
    loaded, _ = data_hub_datasets.take(project, dataset, user, settings)
    return views.HubLoads(loads=loaded)


# --- open points ---


@router.post("/points/accept", dependencies=[analyst])
def accept_points(body: views.AcceptPoints, settings: Config, user: User) -> views.HubOverview:
    accept.accept_points(settings.postgres_dsn, body, Person.of(user))
    return overview.read_overview(settings, _today())


@router.post("/points/reopen", dependencies=[analyst])
def reopen_point(body: views.ReopenPoint, settings: Config) -> views.HubOverview:
    accept.reopen_point(settings.postgres_dsn, body.point_id)
    return overview.read_overview(settings, _today())


@router.get("/points/no_esg/companies.csv", response_class=Response)
def export_companies_without_esg(settings: Config) -> Response:
    rows = [company.model_dump() for company in overview.read_companies_without_esg(settings.postgres_dsn)]
    return _csv(table_csv(rows, views.CompanyWithoutEsg.model_fields), "companies-without-esg")


@router.get("/points/no_esg/companies")
def list_companies_without_esg(settings: Config) -> views.CompaniesWithoutEsg:
    """The companies of the point `no_esg`, the largest weight first."""
    return views.CompaniesWithoutEsg(companies=overview.read_companies_without_esg(settings.postgres_dsn))


# --- states ---


@router.get("/states")
def list_states(settings: Config) -> views.HubStates:
    """The released states: the one in use, then the earlier ones, the newest first."""
    return overview.read_released_states(settings.postgres_dsn)


@router.get("/states/{state_id}")
def get_state(state_id: str, settings: Config) -> views.HubState:
    return overview.read_state(settings.postgres_dsn, state_id)


@router.get("/states/{state_id}/compare")
def compare_state(state_id: str, settings: Config) -> views.StateComparison:
    """The state against the one in use, or a released one against the one before it."""
    return compare.read_figures(settings.postgres_dsn, state_id).comparison


@router.get("/states/{state_id}/positions.csv", response_class=Response)
def export_positions(
    state_id: str, settings: Config, portfolio: str | None = None, kind: views.PositionChange | None = None, q: str = "",
) -> Response:
    rows = compare.changed_positions(settings.postgres_dsn, state_id, compare.PositionFilter(portfolio=portfolio, kind=kind, q=q))
    return _csv(table_csv([row.model_dump() for row in rows], views.ChangedPosition.model_fields), f"positions-{state_id}")


@router.get("/states/{state_id}/positions")
def list_positions(
    state_id: str, settings: Config, portfolio: str | None = None, kind: views.PositionChange | None = None, q: str = "", offset: Offset = 0,
    limit: Limit = 100,
) -> views.ChangedPositions:
    """Positions that are new, sold, or changed by more than 0.1 points."""
    rows = compare.changed_positions(settings.postgres_dsn, state_id, compare.PositionFilter(portfolio=portfolio, kind=kind, q=q))
    return views.ChangedPositions(total=len(rows), rows=rows[offset : offset + limit])


@router.get("/states/{state_id}/preview/{portfolio}")
def preview_portfolio(state_id: str, portfolio: str, settings: Config) -> views.StatePortfolio:
    """A portfolio as it will look once the state is released."""
    return compare.preview(settings.postgres_dsn, state_id, portfolio)


@router.post("/states/{state_id}/send", dependencies=[analyst])
def send_state(state_id: str, body: views.SendState, user: User, settings: Config) -> views.HubState:
    return steps.send(settings.postgres_dsn, state_id, body, user, _today())


@router.post("/states/{state_id}/take-back", dependencies=[analyst])
def take_state_back(state_id: str, settings: Config) -> views.HubState:
    return steps.take_back(settings.postgres_dsn, state_id)


@router.post("/states/{state_id}/release", dependencies=[approver])
def release_state(state_id: str, user: User, settings: Config) -> views.HubState:
    """Answers `applying`, or `scheduled` for a later date: the worker writes the data."""
    return steps.release(settings.postgres_dsn, state_id, user, _today())


@router.post("/states/{state_id}/send-back", dependencies=[approver])
def send_state_back(state_id: str, body: views.StateReason, user: User, settings: Config) -> views.HubState:
    return steps.send_back(settings.postgres_dsn, state_id, body.reason, user)


@router.post("/states/{state_id}/retry", dependencies=[approver])
def retry_release(state_id: str, user: User, settings: Config) -> views.HubState:
    return steps.retry(settings.postgres_dsn, state_id, user)


@router.post("/states/{state_id}/go-back", dependencies=[analyst])
def ask_to_go_back(state_id: str, body: views.StateReason, user: User, settings: Config) -> views.HubState:
    """Asks an approver to put the state before this one in use again."""
    return steps.ask_to_go_back(settings.postgres_dsn, state_id, body.reason, user)


@router.post("/states/{state_id}/go-back/approve", dependencies=[approver])
def approve_going_back(state_id: str, user: User, settings: Config) -> views.HubState:
    return steps.approve_going_back(settings.postgres_dsn, state_id, user)


@router.post("/states/{state_id}/go-back/refuse", dependencies=[approver])
def refuse_going_back(state_id: str, body: views.StateReason, user: User, settings: Config) -> views.HubState:
    return steps.refuse_going_back(settings.postgres_dsn, state_id, body.reason, user)


@router.post("/states/{state_id}/go-back/withdraw", dependencies=[analyst])
def withdraw_going_back(state_id: str, settings: Config) -> views.HubState:
    return steps.withdraw_going_back(settings.postgres_dsn, state_id)


# --- Argus datasets ---


@datasets_router.get("")
def list_received_datasets(settings: Config) -> views.ReceivedDatasets:
    """Per project, add-on and year: the version in use and the newest one handed over."""
    return views.ReceivedDatasets(datasets=data_hub_datasets.received(settings))


@datasets_router.get("/values")
def list_released_values(user: User, settings: Config, company: str | None = None, portfolio: str | None = None) -> views.ReleasedValues:
    """The values in use of one company, or of the companies a portfolio holds; the latter needs the grant for holdings."""
    if company:
        return views.ReleasedValues(values=released_values.values_of_company(settings.postgres_dsn, company))
    if not portfolio:
        raise HTTPException(422, "Choose a company or a portfolio.")
    if "holdings_reader" not in user.roles:
        raise HTTPException(403, "Requires role 'holdings_reader'")
    return views.ReleasedValues(values=released_values.values_of_portfolio(settings.postgres_dsn, portfolio))
