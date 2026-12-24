"""Own voting policies (spec proxy-desk, slice 3): saving, sending for release and comparing them, a correction that
becomes a draft, and the provider file they are compared with. Activating stays in `stewardship_policies`."""

from __future__ import annotations

import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.api.inbox.records import end_send_back
from arp.api.routers.stewardship_voting import POLICY, BacktestIn, _run, start_backtest
from arp.api.routers.stewardship_voting_reviews import PastVoteRating
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db.session import require_dsn
from arp.domains.stewardiq import vote_builder, vote_compare, vote_effects, vote_provider, vote_reviews
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.stewardship import voting_policies
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.sample import load_sample

router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])
MAX_PROVIDER_FILE = 20_000_000
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class OwnPolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    from_version: int
    limits: dict[str, dict[str, bool | int | float | str | None]] = {}
    content: dict | None = None
    description: str | None = Field(default=None, max_length=voting_policies.MAX_DESCRIPTION)
    generate_tests: bool | None = None  # make the tests of the rules that differ from the source version
    empty: bool | None = None  # no rules, no required position: every item waits for an analyst


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    description: str | None = Field(default=None, max_length=voting_policies.MAX_DESCRIPTION)


class ExamplesAdded(BaseModel):
    added: list[str]


class SavedVersion(BaseModel):
    version: int


class PolicyNumbers(BaseModel):
    version: int
    for_: int = Field(alias="for")
    against: int
    abstain: int
    refer: int
    decided: int
    compared: int
    agree: int


class LastPolicyNumbers(PolicyNumbers):
    comparison_id: str
    compared_with: Literal["own", "provider", "fund"]
    provider: str | None


class ChangedLimit(BaseModel):
    issue_id: str
    parameter: str
    house: bool | int | float | str | None
    value: bool | int | float | str | None


class VotingPolicy(BaseModel):
    version: int
    name: str
    description: str | None
    rules_on: int
    rules_total: int
    example: bool  # the newest version of the name is the one `POST /policies/examples` saved
    status: Literal["active", "own", "waiting"]
    author: str
    created_at: datetime | None  # None: the bundled draft
    changed_limits: list[ChangedLimit]
    numbers: LastPolicyNumbers | None


class VotingPolicies(BaseModel):
    policies: list[VotingPolicy]


class ComparisonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    versions: list[int] = Field(min_length=1, max_length=5)
    against: Literal["own", "provider", "fund"] = "own"
    provider: str | None = None
    with_corrections: bool = False


class ComparisonStarted(BaseModel):
    comparison_id: str


class ComparedItem(BaseModel):
    item_id: str
    meeting_id: str
    description: str | None
    company_name: str | None
    meeting_date: date | None
    directions: dict[str, str]  # version -> direction
    vote: str | None


class ComparedYear(BaseModel):
    year: int
    own_items: int
    researched_items: int


class PolicyComparison(BaseModel):
    comparison_id: str
    status: Literal["queued", "running", "done", "failed"]
    requested: list[int]  # the versions asked for; `versions` has their numbers once it is done
    against: Literal["own", "provider", "fund"]
    provider: str | None
    with_corrections: bool
    created_by: str
    created_at: datetime
    error: str | None
    versions: list[PolicyNumbers]
    items: list[ComparedItem]
    items_total: int
    years: list[ComparedYear]
    left_out: int  # corrections that contradict each other


class PolicyComparisons(BaseModel):
    comparisons: list[PolicyComparison]


class ProviderFileLoaded(BaseModel):
    message: str


# --- Policies ----------------------------------------------------------------------------------------------------


@router.get("/policies", response_model=VotingPolicies)
def get_policies(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The house policy, then the newest version of every own policy that was never activated."""
    dsn = require_dsn(settings)
    store = PolicyStore(dsn)
    active, activated = store.active_version(POLICY), {a["version"] for a in store.activations(POLICY)}
    house, sent = store.active(POLICY), voting_policies.released(dsn)
    done = [d for d in vote_compare.listed(dsn) if d["status"] == "done"]
    meta, away = {v["version"]: v for v in store.versions(POLICY)}, voting_policies.hidden(dsn)
    rows = [{**meta[active], "name": voting_policies.HOUSE, "status": "active", "content": house}]
    own = voting_policies.shown(dsn, store.named(POLICY), activated, away)
    rows += [{**p, "status": "waiting" if p["version"] in sent else "own"} for p in own]
    names = store.names(POLICY)
    rows += [{**meta[v], "name": names[v], "status": "waiting", "content": store.content(POLICY, v)}
             for v in voting_policies.waiting_versions(sent, names, activated, {p["version"] for p in own}, away)]  # fmt: skip
    made = voting_policies.examples(dsn)
    return {"policies": [
        {**row, "author": row["created_by"], "changed_limits": voting_policies.changed_limits(row["content"], house),
         "numbers": vote_compare.newest_numbers(done, row["version"]), "description": row["content"].get("description"),
         **dict(zip(("rules_on", "rules_total"), voting_policies.rule_count(row["content"]), strict=True)),
         "example": made.get(row["name"].casefold()) == row["version"]}
        for row in rows
    ]}  # fmt: skip


@router.post("/policies", status_code=201, response_model=SavedVersion)
def post_policy(body: OwnPolicyIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Save an own policy and compare it with the active version. 409 when somebody saved a newer version of it meanwhile."""
    store = PolicyStore(require_dsn(settings))

    def save(s) -> int:
        voting_policies.lock_saving(s)
        named = store.named(POLICY)
        refusal = voting_policies.outdated(named, body.name, body.from_version, store.names(POLICY)) or voting_policies.newer_draft(named, body.name, body.from_version, store.active_version(POLICY))
        if refusal:
            raise HTTPException(409, refusal)
        return _save(settings, principal, body.name, body.from_version, body.limits, body.content, body)

    return {"version": _run(settings, save)}


def _save(settings: Settings, principal: Principal, name: str, source: int, limits: dict, content: dict | None = None, options: OwnPolicyIn | None = None) -> int:
    dsn = require_dsn(settings)
    store = PolicyStore(dsn)
    try:
        base = store.content(POLICY, source)
    except KeyError:
        raise HTTPException(404, f"Unknown version {source}") from None
    try:
        if options and options.empty:
            changed = voting_policies.empty(base, name, options.description)
        else:
            voting_policies.check_shape(content or base)
            changed = voting_policies.with_limits(content or base, limits)
        described = options.description if options and options.description else changed.get("description")
        changed = voting_policies.with_criteria({**changed, "name": name, **({"description": described} if described else {})}, vote_builder.all_definitions(dsn))
        if options and options.generate_tests and not options.empty:
            changed = voting_policies.with_generated_tests(changed, base)
        version = store.save(POLICY, changed, f"{name}, from version {source}", principal.user_id, load_sample())
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, str(e)) from None
    voting_policies.show(dsn, name, principal.user_id)
    _compare(settings, principal, {"versions": [store.active_version(POLICY), version], "against": "own", "provider": None, "with_corrections": False})
    return version


@router.post("/policies/{version}/release", status_code=202)
def post_release(version: int, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Send an own policy for release: it waits for a second person, and its backtest against the active version starts."""
    dsn = require_dsn(settings)
    store = PolicyStore(dsn)
    names = store.names(POLICY)
    if version not in names:
        raise HTTPException(404, f"Unknown own policy {version}")
    if (store.content(POLICY, version).get("name") or "").casefold() in voting_policies.hidden(dsn):
        raise HTTPException(409, voting_policies.RESTORE_FIRST)
    seasons = _run(settings, vote_reviews.researched_years)
    if not seasons:
        raise HTTPException(422, "No meeting has finished research, so there is nothing to test the policy on")
    try:
        voting_policies.release(dsn, version, principal.user_id)
    except voting_policies.AlreadyReleased:
        raise HTTPException(409, "Already sent for release") from None
    try:
        backtest = start_backtest(BacktestIn(version=version, baseline_version=store.active_version(POLICY), seasons=seasons), settings, principal)
    except Exception:
        voting_policies.take_back(dsn, version)
        raise
    end_send_back(dsn, f"steward:guideline_version:{version}")
    return backtest


def _own(dsn: str, store: PolicyStore, version: int) -> str:
    """The name of an own policy that may be renamed or hidden: not the active version, not one that waits for release."""
    names = store.names(POLICY)
    if version == store.active_version(POLICY):
        raise HTTPException(409, voting_policies.HOUSE_FIXED)
    if version not in names:
        raise HTTPException(404, f"Unknown own policy {version}")
    if voting_policies.waiting(dsn, names[version], names, {a["version"] for a in store.activations(POLICY)}):
        raise HTTPException(409, voting_policies.WAITS)
    return names[version]


@router.post("/policies/{version}/rename", status_code=201, response_model=SavedVersion)
def post_rename(version: int, body: RenameIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Save the policy again under another name; the old name is hidden. A name of a policy that is shown is refused."""
    dsn = require_dsn(settings)
    store = PolicyStore(dsn)

    def rename(s) -> int:
        voting_policies.lock_saving(s)
        old = _own(dsn, store, version)
        taken = {p["name"].casefold() for p in voting_policies.shown(dsn, store.named(POLICY), {a["version"] for a in store.activations(POLICY)})} | {voting_policies.HOUSE.casefold()}
        if body.name.casefold() in taken - {old.casefold()}:
            raise HTTPException(422, voting_policies.DUPLICATE)
        content = {**store.content(POLICY, version), "name": body.name}
        if body.description is not None:
            content["description"] = body.description
        saved = store.save(POLICY, content, f"{body.name}, renamed from {old}", principal.user_id, load_sample())
        if old.casefold() != body.name.casefold():
            voting_policies.hide(dsn, old, principal.user_id)
        voting_policies.show(dsn, body.name, principal.user_id)
        return saved

    return {"version": _run(settings, rename)}


@router.delete("/policies/{version}", status_code=204)
def delete_policy(version: int, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> Response:
    """Hide an own policy: no version is deleted."""
    dsn = require_dsn(settings)
    voting_policies.hide(dsn, _own(dsn, PolicyStore(dsn), version), principal.user_id)
    return Response(status_code=204)


@router.post("/policies/{version}/restore", status_code=204)
def post_restore(version: int, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> Response:
    dsn = require_dsn(settings)
    voting_policies.show(dsn, _own(dsn, PolicyStore(dsn), version), principal.user_id)
    return Response(status_code=204)


@router.post("/policies/examples", status_code=201, response_model=ExamplesAdded)
def post_examples(settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Add the example policies that do not exist yet, each starting from the active version."""
    try:
        return {"added": vote_builder.add_examples(require_dsn(settings), principal.user_id)}
    except vote_builder.NoRules:
        raise HTTPException(409, voting_policies.NO_RULES) from None


@router.post("/corrections/{item_id}/draft", response_model=PastVoteRating)
def post_draft(item_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Put a rule correction into the own policy `House policy, draft`."""
    dsn = require_dsn(settings)

    def read(s) -> tuple[dict, list[vote_effects.Case]]:
        correction = vote_reviews.correction(dsn, item_id)
        if correction["cause"] not in vote_reviews.RULE_CAUSES:
            raise VoteRefused(422, "Only a rule can go into a draft")
        return correction, vote_effects.researched_cases(s)

    correction, cases = _run(settings, read)

    def draft(s) -> dict:
        voting_policies.lock_saving(s)
        return vote_reviews.use(dsn, item_id, "in_draft", lambda: _add_to_draft(correction, cases, settings, principal))

    return _run(settings, draft)


def _add_to_draft(correction: dict, cases: list[vote_effects.Case], settings: Settings, principal: Principal) -> None:
    store = PolicyStore(require_dsn(settings))
    active = store.active_version(POLICY)
    newer = [p["version"] for p in store.named(POLICY) if p["name"].casefold() == voting_policies.DRAFT.casefold() and p["version"] > active]
    source = newer[0] if newer else active
    limits = vote_effects.fitting_limits(correction, store.content(POLICY, source), cases)
    _save(settings, principal, voting_policies.DRAFT, source, limits)


# --- Comparisons -------------------------------------------------------------------------------------------------


def _compare(settings: Settings, principal: Principal, body: dict) -> str:
    dsn = require_dsn(settings)
    comparison_id = vote_compare.create(dsn, _run(settings, vote_compare.check_request, dsn, body), principal.user_id)
    try:
        enqueue(dsn, "vote_comparison", {"comparison_id": comparison_id, "settings": settings_patch(settings)})
    except Exception:  # no job: nothing would ever end the comparison
        vote_compare.fail(dsn, comparison_id, "The comparison could not be started")
        raise
    return comparison_id


def _comparison_out(doc: dict, with_items: bool = True) -> dict:
    result = doc.get("result") or {"versions": [], "items": [], "items_total": 0, "years": [], "left_out": 0}
    return {**doc, "requested": doc["versions"], **result, "items": result["items"] if with_items else []}


@router.post("/comparisons", status_code=202, response_model=ComparisonStarted)
def post_comparison(body: ComparisonIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    return {"comparison_id": _compare(settings, principal, body.model_dump())}


@router.get("/comparisons", response_model=PolicyComparisons)
def list_comparisons(latest: bool = False, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The comparisons, newest first and without their items; `latest` gives only the newest one, with its items."""
    docs = vote_compare.listed(require_dsn(settings))
    return {"comparisons": [_comparison_out(d, latest) for d in (docs[:1] if latest else docs)]}


@router.get("/comparisons/{comparison_id}", response_model=PolicyComparison)
def get_comparison(comparison_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _comparison_out(_run(settings, lambda _s: vote_compare.get(require_dsn(settings), comparison_id)))


# --- The provider's file -----------------------------------------------------------------------------------------


def _file_name(given: str | None) -> str:
    """The uploaded file's own name, which keeps the rows of two files apart, short enough for the disk."""
    name = Path(given or "").name[-60:]
    return "provider.csv" if name in ("", ".", "..") else name


@router.post("/provider-file", response_model=ProviderFileLoaded)
def post_provider_file(file: UploadFile, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst"))) -> dict:
    """Load a voting provider's recommendations, as `arp voting load-provider` does."""
    data = file.file.read(MAX_PROVIDER_FILE + 1)
    if len(data) > MAX_PROVIDER_FILE:
        raise HTTPException(413, "The file is larger than 20 MB")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / _file_name(file.filename)
        path.write_bytes(data)
        try:
            return {"message": vote_provider.load_provider(path, require_dsn(settings))}
        except UnicodeDecodeError:
            raise HTTPException(422, "The file is not a UTF-8 CSV file") from None
        except ClientInputError as e:
            raise HTTPException(422, str(e)) from None
