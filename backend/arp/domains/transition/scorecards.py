"""Versioned scorecard store (D10) and the preview endpoint's evaluation (D22). The store does not look the project
up: the transition router does, and ratings (ratings.py) keep their rows here under a project id of their own."""

from __future__ import annotations

import copy
import uuid

from sqlalchemy import func, select

from arp.db.postgres_models import ScorecardModel
from arp.domains.transition.inputs import COMPANY_FIELDS
from arp.domains.transition.store import Conflict, NotFound, tx

COMPUTED_FIELDS = (*COMPANY_FIELDS, "abatement_on_l_or_m_tech_pct")


def _definition(row: ScorecardModel) -> dict:
    gates = row.conditional_functions_jsonb or {}
    if gates.get("format") == 2:  # a rating of format 2 (spec rating-builder-2): the columns hold pillars and rules
        return {"pillars": row.groups_jsonb, "rules": gates["rules"], "rating_scale": row.rating_scale_jsonb,
                "provisional_below": gates["provisional_below"]}
    groups = [{**g, "indicators": row.indicator_rules_jsonb.get(g["id"], [])} for g in row.groups_jsonb]
    return {"groups": groups, "rating_scale": row.rating_scale_jsonb, "gates": row.conditional_functions_jsonb}


def _copy_of(row: ScorecardModel) -> dict:
    """The row's definition columns, for the next version."""
    return {c: copy.deepcopy(getattr(row, c)) for c in ("groups_jsonb", "indicator_rules_jsonb",
                                                        "conditional_functions_jsonb", "rating_scale_jsonb")}


def _version(row: ScorecardModel) -> dict:
    return {"version": row.version, "status": row.status, "definition": _definition(row),
            "created_by": row.created_by, "ratified_by": row.ratified_by}


def _rows(session, project_id: str, scorecard_id: str) -> list[ScorecardModel]:
    rows = list(session.scalars(select(ScorecardModel).where(
        ScorecardModel.project_id == project_id, ScorecardModel.scorecard_id == scorecard_id
    ).order_by(ScorecardModel.version)))
    if not rows:
        raise NotFound(f"unknown scorecard {scorecard_id}")
    return rows


def _summary(rows: list[ScorecardModel]) -> dict:
    latest = rows[-1]
    return {"id": latest.scorecard_id, "scorecard_id": latest.scorecard_id, "name": latest.name,
            "version": latest.version, "status": latest.status, "versions": [_version(r) for r in rows]}


def create_scorecard(project_id: str, body: dict, by: str, id_prefix: str, columns: dict) -> dict:
    """`columns` are the row's columns of an already validated definition (a rating of format 2)."""
    with tx() as session:
        row = ScorecardModel(scorecard_id=f"{id_prefix}_{uuid.uuid4().hex[:12]}", version=1, project_id=project_id,
                             name=body.get("name") or "Scorecard", status="draft", created_by=by, **columns)
        session.add(row)
        session.flush()
        return _summary([row])


def list_scorecards(project_id: str) -> list[dict]:
    with tx() as session:
        rows = session.scalars(select(ScorecardModel).where(ScorecardModel.project_id == project_id)
                               .order_by(ScorecardModel.created_at, ScorecardModel.version))
        by_id: dict[str, list[ScorecardModel]] = {}
        for row in rows:
            by_id.setdefault(row.scorecard_id, []).append(row)
        return [_summary(versions) for versions in by_id.values()]


def get_scorecard(project_id: str, scorecard_id: str) -> dict:
    with tx() as session:
        return _summary(_rows(session, project_id, scorecard_id))


def new_version(project_id: str, scorecard_id: str, body: dict | None, by: str, columns: dict | None = None) -> dict:
    """A new draft `v + 1`: the `columns` (see create_scorecard), else a copy of the latest."""
    with tx() as session:
        _lock(session, scorecard_id)
        rows = _rows(session, project_id, scorecard_id)
        latest = rows[-1]
        columns = columns or _copy_of(latest)
        row = ScorecardModel(scorecard_id=scorecard_id, version=latest.version + 1, project_id=project_id,
                             name=(body or {}).get("name") or latest.name, status="draft", created_by=by, **columns)
        session.add(row)
        session.flush()
        return _version(row)


def _lock(session, scorecard_id: str) -> None:
    """One writer per scorecard until the transaction ends: an edit and a ratify, or two new versions, cannot both read
    the same draft (READ COMMITTED would let each write its own columns, or both pick `latest + 1`)."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"scorecard:{scorecard_id}"))))


def _one(session, project_id: str, scorecard_id: str, version: int) -> ScorecardModel:
    _lock(session, scorecard_id)
    row = next((r for r in _rows(session, project_id, scorecard_id) if r.version == version), None)
    if row is None:
        raise NotFound(f"scorecard {scorecard_id} has no version {version}")
    if row.status == "ratified":
        raise Conflict(f"scorecard version {version} is ratified")
    return row


def update_version(project_id: str, scorecard_id: str, version: int, body: dict, by: str, columns: dict) -> dict:
    with tx() as session:
        row = _one(session, project_id, scorecard_id, version)
        for column, value in columns.items():
            setattr(row, column, value)
        row.name = body.get("name") or row.name
        return _version(row)


def ratify_version(project_id: str, scorecard_id: str, version: int, by: str) -> dict:
    with tx() as session:
        row = _one(session, project_id, scorecard_id, version)
        row.status, row.ratified_by = "ratified", by
        return _version(row)


