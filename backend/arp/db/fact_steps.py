"""What stands before and after a stored value in its trail (spec evidence-chain-pilot): the model calls it was read with, and the
versions it was published as. `company_view.trail` asks for both at once for all versions of a fact."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.core.review_state import same_value
from arp.db import models as m
from arp.db.postgres_models import PublishedFactModel, ReleaseModel
from arp.db.trace_models import ModelCall

CallsState = Literal["linked", "not_recorded", "same_as_newer", "none"]


class CallOut(BaseModel):
    call_id: int
    role: str
    model: str
    prompt_version: str
    called_at: datetime
    available: bool  # false once the call was deleted, with its prompt and answer


class PublishedOut(BaseModel):
    fact_id: str
    version: int
    release_id: str
    valid_from: datetime
    restored: bool  # a withdrawal put this earlier value back
    withdrawn_at: datetime | None


def model_steps(session: Session, versions: Sequence[m.CompanyFact]) -> dict[int, tuple[CallsState, list[CallOut]]]:
    """The calls of each version, by fact id. `versions` go from old to new; the newest version of an observation shows its calls."""
    newest = {v.observation_id: v.id for v in versions}
    link, o = m.ObservationCall, m.FieldObservation
    calls: dict[int, list[CallOut]] = {}
    for row, live_id in session.execute(
            select(link, ModelCall.call_id).outerjoin(ModelCall, ModelCall.call_id == link.call_id)
            .where(link.observation_id.in_(newest)).order_by(link.call_id)):
        calls.setdefault(row.observation_id, []).append(CallOut(
            call_id=row.call_id, role=row.role, model=row.model, prompt_version=row.prompt_version, called_at=row.called_at,
            available=live_id is not None))
    read_by_model = set(session.scalars(
        select(o.id).join(m.Run, m.Run.run_id == o.run_id)
        .where(o.id.in_(newest), o.source_kind == m.SourceKind.EXTRACTION, m.Run.run_type == "extraction")))

    def of(v: m.CompanyFact) -> tuple[CallsState, list[CallOut]]:
        own = calls.get(v.observation_id, [])
        if not own:
            return ("not_recorded" if v.observation_id in read_by_model else "none"), []
        return ("linked", own) if newest[v.observation_id] == v.id else ("same_as_newer", [])

    return {v.id: of(v) for v in versions}


def published_versions(session: Session, versions: Sequence[m.CompanyFact]) -> dict[int, list[PublishedOut]]:
    """What each version was published as, by fact id. A published row stands under the newest version with its observation, its
    value and its period; a row that fits none is left out. `versions` go from old to new."""
    p, out = PublishedFactModel, {v.id: [] for v in versions}
    for row, withdrawn_at in session.execute(
            select(p, ReleaseModel.withdrawn_at).join(ReleaseModel, ReleaseModel.release_id == p.release_id)
            .where(p.observation_id.in_({v.observation_id for v in versions})).order_by(p.version)):
        fits = [v.id for v in versions if v.observation_id == row.observation_id and same_value(v.value, row.value)
                and (v.period_end.isoformat() if v.period_end else "") == row.period_end]
        if fits:
            out[fits[-1]].append(PublishedOut(
                fact_id=row.fact_id, version=row.version, release_id=row.release_id, valid_from=row.valid_from,
                restored=row.restored_from is not None, withdrawn_at=withdrawn_at))
    return out
