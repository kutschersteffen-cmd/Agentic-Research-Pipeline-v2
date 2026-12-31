"""Data Hub: Data Checks (spec data-checks). The rules of the ontology, what breaks them, and the gaps a person accepted."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from arp.api.auth import Principal, require_holdings_reader, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.data_hub.checks import page, run
from arp.domains.data_hub.ontology import export

router = APIRouter(prefix="/api/data-hub/checks", tags=["data-hub"], dependencies=[Depends(require_holdings_reader)])
Analyst = Annotated[Principal, Depends(require_role("analyst"))]


def _dsn(settings: Settings = Depends(settings_dep)) -> str:
    return require_dsn(settings)


Dsn = Annotated[str, Depends(_dsn)]


class AcceptIn(BaseModel):
    key: str
    reason: str


class ReopenIn(BaseModel):
    key: str


@router.get("")
def read_checks(dsn: Dsn) -> page.ChecksState:
    return page.read_state(dsn)


@router.post("", status_code=202)
def start_check(_: Analyst, dsn: Dsn) -> page.ChecksState:
    """Queues a check unless one is queued or running."""
    run.start_check(dsn)
    return page.read_state(dsn)


@router.get("/model/{file}")
def download_model(file: str) -> Response:
    """`ontology.ttl`, `mapping.ttl` or `rules.ttl`, written from the code as `arp ontology export` writes them."""
    if file not in export.FILES:
        raise HTTPException(404, "Unknown file.")
    with tempfile.TemporaryDirectory() as directory:
        try:
            paths = export.export_ontology(Path(directory))
        except export.MissingRdfExtra as exc:
            raise HTTPException(503, str(exc)) from exc
        content = next(p for p in paths if p.name == file).read_bytes()
    return Response(content, media_type="text/turtle", headers={"Content-Disposition": f'attachment; filename="arp-{file}"'})


@router.get("/{rule_id}")
def read_rule(rule_id: str, dsn: Dsn) -> page.RulePage:
    return page.read_rule(dsn, rule_id)


@router.post("/{rule_id}/accept", status_code=201)
def accept_gap(rule_id: str, body: AcceptIn, user: Analyst, dsn: Dsn) -> dict:
    return page.accept(dsn, rule_id, body.key, body.reason, user.name)


@router.post("/{rule_id}/reopen", status_code=204)
def reopen_gap(rule_id: str, body: ReopenIn, _: Analyst, dsn: Dsn) -> Response:
    page.reopen(dsn, rule_id, body.key)
    return Response(status_code=204)
