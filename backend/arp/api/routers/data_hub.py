"""Data Hub (spec `data-hub`, slice 2): files collect in one new data state, which an approver releases."""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile

from arp.api.auth import require_holdings_reader, require_role
from arp.api.deps import Limit, Offset
from arp.domains.data_hub.states import views

router = APIRouter(prefix="/api/data-hub", tags=["data-hub"], dependencies=[Depends(require_holdings_reader)])
datasets_router = APIRouter(prefix="/api/data-hub/datasets", tags=["data-hub"])  # what companies report, no holdings
analyst, approver = Depends(require_role("analyst")), Depends(require_role("approver"))


def _not_built() -> NoReturn:
    raise HTTPException(501, "Not built yet.")


@router.get("/state")
def get_overview() -> views.HubOverview:
    """The state in use, the new one, the one that waits, and what is open."""
    _not_built()


# --- loads ---


@router.post("/loads/check", dependencies=[analyst])
def check_file(
    file: UploadFile = File(...), feed: views.FileFeed = Form(...), source_id: str | None = Form(None), as_of: str | None = Form(None),
    columns: str | None = Form(None, description='JSON: {"<header>": "<field>" or null}'),
) -> views.LoadCheck:
    """What the file holds and what is wrong with it; nothing is stored."""
    _not_built()


@router.post("/loads", status_code=201, dependencies=[analyst])
def load_file(
    file: UploadFile = File(...), feed: views.FileFeed = Form(...), source_id: str | None = Form(None), as_of: str | None = Form(None),
    columns: str | None = Form(None, description='JSON: {"<header>": "<field>" or null}'), replace: bool = Form(False),
    remember: bool = Form(False), keep_held: bool = Form(True),
) -> views.HubLoads:
    """Puts the file into the new state, one load per portfolio or index it holds. A Security Master file needs an approver."""
    _not_built()


@router.get("/loads")
def list_loads(feed: views.FeedName | None = None, limit: Limit = 50, before: str | None = None) -> views.HubLoads:
    """Newest first; `before` is the `loaded_at` of the last row seen."""
    _not_built()


@router.get("/loads/{load_id}.csv", response_class=Response)
def export_load(load_id: str) -> Response:
    _not_built()


@router.get("/loads/{load_id}")
def get_load(load_id: str) -> views.HubLoadDetail:
    _not_built()


@router.post("/loads/{load_id}/undo", dependencies=[analyst])
def undo_load(load_id: str) -> views.HubLoad:
    """Takes a load out of the new state."""
    _not_built()


@router.post("/loads/{load_id}/jumps", dependencies=[analyst])
def decide_jump(load_id: str, body: views.JumpDecision) -> views.HubLoadDetail:
    """Keeps a value that changed a lot, or leaves it out."""
    _not_built()


@router.post("/feeds/esg/pull", status_code=201, dependencies=[analyst])
def pull_esg_data(month: str | None = None, provider: str = "default", replace: bool = False) -> views.HubLoads:
    """Fetches a month's ESG file (last month) into the new state."""
    _not_built()


@router.post("/feeds/datasets/take", status_code=201, dependencies=[analyst])
def take_dataset(body: views.TakeDataset) -> views.HubLoads:
    """Takes in a dataset version an Argus project handed over earlier."""
    _not_built()


# --- open points ---


@router.post("/points/accept", dependencies=[analyst])
def accept_points(body: views.AcceptPoints) -> views.HubOverview:
    _not_built()


@router.post("/points/reopen", dependencies=[analyst])
def reopen_point(body: views.ReopenPoint) -> views.HubOverview:
    _not_built()


# --- states ---


@router.get("/states")
def list_states() -> views.HubStates:
    """The released states, newest first."""
    _not_built()


@router.get("/states/{state_id}")
def get_state(state_id: str) -> views.HubState:
    _not_built()


@router.get("/states/{state_id}/compare")
def compare_state(state_id: str) -> views.StateComparison:
    """The state against the one in use, or a released one against the one before it."""
    _not_built()


@router.get("/states/{state_id}/positions.csv", response_class=Response)
def export_positions(state_id: str, portfolio: str | None = None, kind: views.PositionChange | None = None, q: str = "") -> Response:
    _not_built()


@router.get("/states/{state_id}/positions")
def list_positions(
    state_id: str, portfolio: str | None = None, kind: views.PositionChange | None = None, q: str = "", offset: Offset = 0, limit: Limit = 100,
) -> views.ChangedPositions:
    """Positions that are new, sold, or changed by more than 0.1 points."""
    _not_built()


@router.get("/states/{state_id}/preview/{portfolio}")
def preview_portfolio(state_id: str, portfolio: str) -> views.StatePortfolio:
    """A portfolio as it will look once the state is released."""
    _not_built()


@router.post("/states/{state_id}/send", dependencies=[analyst])
def send_state(state_id: str, body: views.SendState) -> views.HubState:
    _not_built()


@router.post("/states/{state_id}/take-back", dependencies=[analyst])
def take_state_back(state_id: str) -> views.HubState:
    _not_built()


@router.post("/states/{state_id}/release", dependencies=[approver])
def release_state(state_id: str) -> views.HubState:
    """Answers `applying`, or `scheduled` for a later date: the worker writes the data."""
    _not_built()


@router.post("/states/{state_id}/send-back", dependencies=[approver])
def send_state_back(state_id: str, body: views.StateReason) -> views.HubState:
    _not_built()


@router.post("/states/{state_id}/retry", dependencies=[approver])
def retry_release(state_id: str) -> views.HubState:
    _not_built()


@router.post("/states/{state_id}/go-back", dependencies=[analyst])
def ask_to_go_back(state_id: str, body: views.StateReason) -> views.HubState:
    """Asks an approver to put the state before this one in use again."""
    _not_built()


@router.post("/states/{state_id}/go-back/approve", dependencies=[approver])
def approve_going_back(state_id: str) -> views.HubState:
    _not_built()


@router.post("/states/{state_id}/go-back/refuse", dependencies=[approver])
def refuse_going_back(state_id: str, body: views.StateReason) -> views.HubState:
    _not_built()


@router.post("/states/{state_id}/go-back/withdraw", dependencies=[analyst])
def withdraw_going_back(state_id: str) -> views.HubState:
    _not_built()


# --- Argus datasets ---


@datasets_router.get("")
def list_received_datasets() -> views.ReceivedDatasets:
    """Per project, add-on and year: the version in use and the newest one handed over."""
    _not_built()


@datasets_router.get("/values")
def list_released_values(company: str | None = None, portfolio: str | None = None) -> views.ReleasedValues:
    """The values in use of one company, or of the companies a portfolio holds."""
    _not_built()
