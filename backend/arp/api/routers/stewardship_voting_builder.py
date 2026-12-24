"""Own criteria, entered values, committees and trying rules (spec proxy-desk-rules-builder, slice 2). Changes need `analyst`;
`trial_router` evaluates without storing and is open to a signed-in viewer."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.api.routers.stewardship_voting import POLICY, _run
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq import vote_builder, vote_trial
from arp.stewardship import voting_policies
from arp.stewardship.config_store import PolicyStore

router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])
trial_router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])


class CriterionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    type: Literal["number", "bool"]
    unit: str | None = None
    level: Literal["company", "director"]
    source: Literal["analyst", "filing", "calculated"]
    form: Literal["DEF 14A", "10-K"] | None = None
    question: str | None = None
    a: str | None = None
    op: Literal["+", "-", "*", "/"] | None = None
    b: str | None = None


class CriterionDefinition(BaseModel):
    key: str
    name: str
    type: Literal["number", "bool"]
    unit: str | None
    level: Literal["company", "director"]
    source: Literal["analyst", "filing", "calculated"]
    form: str | None = None
    question: str | None = None
    a: str | None = None
    op: str | None = None
    b: str | None = None


class CriterionRow(BaseModel):
    key: str
    name: str | None
    group: str
    type: str
    unit: str | None
    level: str
    source: str
    source_label: str | None
    own: bool
    definition: CriterionDefinition | None
    used_by: int


class Criteria(BaseModel):
    criteria: list[CriterionRow]


class ValueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: bool | int | float | None
    director_name: str | None = None


class ValueSaved(BaseModel):
    key: str
    value: bool | int | float | None
    director_name: str | None


class CommitteeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    topics: list[Literal["environment", "social", "audit"]]
    chair: str
    members: list[str] = []
    page: int | None = None
    quote: str
    document_id: str


class Committee(CommitteeIn):
    by: str
    at: str


class CommitteesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    committees: list[CommitteeIn]


class Committees(BaseModel):
    committees: list[Committee]


class EvaluationsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int | None = None
    content: dict | None = None
    baseline_version: int | None = None
    meeting_ids: list[str] | None = Field(default=None, max_length=vote_trial.MAX_MEETINGS)


class EvaluatedItem(BaseModel):
    item_id: str
    direction: str
    baseline_direction: str | None
    trace: list[dict] | None = None


class EvaluatedMeeting(BaseModel):
    meeting_id: str
    items: list[EvaluatedItem]
    unplaced: list[dict] | None = None


class Evaluations(BaseModel):
    meetings: list[EvaluatedMeeting]
    changed: int


class Assume(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, bool | int | float] = {}
    committee: Literal["as_filed", "unknown", "not_up"] = "as_filed"


class RuleTrialIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule: dict
    positions: list[dict]
    criteria: list[dict] = []
    meeting_ids: list[str] = Field(min_length=1, max_length=3)
    assume: Assume = Assume()


class RuleTrialItem(BaseModel):
    item_id: str
    direction: str | None


class RuleTrialMeeting(BaseModel):
    meeting_id: str
    finding: bool | Literal["missing"]
    missing: list[str]
    excepted: bool
    responsible: dict | None
    items: list[RuleTrialItem]
    unplaced: list[dict]


class RuleTrial(BaseModel):
    meetings: list[RuleTrialMeeting]


# --- Criteria ----------------------------------------------------------------------------------------------------


def _shown_contents(dsn: str) -> list[dict]:
    """The house policy and the newest version of every own policy that is shown."""
    store = PolicyStore(dsn)
    activated = {a["version"] for a in store.activations(POLICY)}
    own = voting_policies.shown(dsn, store.named(POLICY), activated)
    return [store.content(POLICY, store.active_version(POLICY)), *(p["content"] for p in own)]


@router.get("/criteria", response_model=Criteria)
def get_criteria(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    dsn = require_dsn(settings)
    return {"criteria": vote_builder.listing(dsn, _shown_contents(dsn))}


@router.post("/criteria", status_code=201, response_model=CriterionDefinition)
def post_criterion(body: CriterionIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    return _run(settings, lambda _s: vote_builder.add_criterion(require_dsn(settings), body.model_dump(exclude_none=True), principal.user_id))


@router.delete("/criteria/{key}", status_code=204)
def delete_criterion(key: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> Response:
    dsn = require_dsn(settings)
    _run(settings, lambda _s: vote_builder.delete_criterion(dsn, key, _shown_contents(dsn), principal.user_id))
    return Response(status_code=204)


# --- Values and committees ---------------------------------------------------------------------------------------


def _changing(settings: Settings, principal: Principal, meeting_id: str, change):
    """Run `change(session)` and, when the meeting has recommendations, evaluate it again under the active version."""
    store = PolicyStore(require_dsn(settings))
    version = store.active_version(POLICY)
    content = store.content(POLICY, version)

    def run(s):
        done = change(s)
        vote_builder.reevaluate(s, meeting_id, content, version, principal.user_id, principal.role)
        return done

    return _run(settings, run)


@router.put("/meetings/{meeting_id}/values/{key}", response_model=ValueSaved)
def put_value(meeting_id: str, key: str, body: ValueIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    _changing(settings, principal, meeting_id, lambda s: vote_builder.put_value(s, meeting_id, key, body.model_dump(), principal.user_id))
    return {"key": key, "value": body.value, "director_name": body.director_name}


@router.get("/meetings/{meeting_id}/committees", response_model=Committees)
def get_committees(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return {"committees": _run(settings, vote_builder.committees_of, meeting_id)}


@router.put("/meetings/{meeting_id}/committees", response_model=Committees)
def put_committees(meeting_id: str, body: CommitteesIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    given = [c.model_dump() for c in body.committees]
    return {"committees": _changing(settings, principal, meeting_id, lambda s: vote_builder.put_committees(s, meeting_id, given, principal.user_id))}


# --- Evaluating without storing ----------------------------------------------------------------------------------


def _content(store: PolicyStore, version: int) -> dict:
    try:
        return store.content(POLICY, version)
    except KeyError:
        raise HTTPException(404, f"Unknown version {version}") from None


@trial_router.post("/evaluations", response_model=Evaluations, response_model_exclude_none=True)
def post_evaluations(body: EvaluationsIn, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("viewer"))) -> dict:
    store = PolicyStore(require_dsn(settings))
    if (body.version is None) == (body.content is None):
        raise HTTPException(422, "Give either version or content")
    content = body.content if body.content is not None else _content(store, body.version)
    baseline = None if body.baseline_version is None else _content(store, body.baseline_version)
    return _run(settings, vote_trial.evaluations, content, baseline, body.meeting_ids)


@trial_router.post("/rules/try", response_model=RuleTrial)
def post_try(body: RuleTrialIn, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("viewer"))) -> dict:
    return {"meetings": _run(settings, vote_trial.try_rule, body.model_dump())}

