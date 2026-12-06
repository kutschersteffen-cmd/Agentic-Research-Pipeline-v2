"""Argus draft flows: an extraction being set up in steps 1 to 3, before any run exists.

One JSON file per flow under `runs_dir/_flows/`, so no worker, Run History or review code ever sees a draft."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from arp.argus.profiles import ProfileOverrides
from arp.core.atomic_io import atomic_write_text, read_text_utf8
from arp.core.auth import Principal
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.schemas.common import CompanyRef, now_iso
from arp.storage.locks import KeyedLock

logger = logging.getLogger(__name__)


def safe_key(value: str) -> str:
    """A company key every documents endpoint accepts (`safe_id`): `Siemens AG` becomes `siemens-ag-<hash>`.
    The hash of the whole value keeps names that slug alike (`ACME, Inc.`, `Acme Inc`) apart, and is stable."""
    try:
        return safe_id(value)
    except UnsafeIdentifierError:
        digest = hashlib.sha1(value.encode()).hexdigest()[:8]
        slug = re.sub(r"[^a-z0-9._-]+", "-", value.lower()).strip("-._")[:100].rstrip("-._")
        return f"{slug}-{digest}" if slug else f"company-{digest}"


class SkippedUpload(BaseModel):
    company_id: str
    filename: str
    duplicate_of: str


class SchemaChoice(BaseModel):
    """What step 3 extracts: a saved schema version."""

    kind: Literal["schema"] = "schema"
    schema_id: str | None = None
    version: int | None = None
    profile: None = None
    pinned: bool = False


class DeskOrigin(BaseModel):
    """The Research Desk chat a flow was started from, and how many fields it took over from that answer."""

    chat_id: int
    title: str
    fields: int


class FlowSettings(BaseModel):
    mode: Literal["cheap", "normal", "max"] = "normal"
    evidence_passages: int | None = Field(default=None, ge=1, le=50)
    batch: bool = False
    # step 3's profile (arp/argus/profiles.py) and what this run changed on top of it; with a profile, its keys win over the three above
    profile: str | None = None
    overrides: ProfileOverrides = ProfileOverrides()


class ArgusFlow(BaseModel):
    flow_id: str
    created_at: str
    updated_at: str
    started_by: str
    started_by_name: str
    step: int = 1  # the furthest step reached, 1..5
    companies: list[CompanyRef] = []
    identity_run_id: str | None = None
    # step 2
    reporting_year: int | None = None  # None reads as the previous calendar year
    source: Literal["upload", "import", "filings", "filings_web"] | None = None
    discovery_run_id: str | None = None
    decisions: dict[str, Literal["kept", "removed"]] = {}
    skipped_uploads: list[SkippedUpload] = []
    # step 3
    schema_choice: SchemaChoice | None = None
    settings: FlowSettings = FlowSettings()
    repeat: dict[str, Literal["skip", "run"]] = {}
    run_id: str | None = None
    # how the flow got its first companies; flows stored before this field read "Typed"
    started_from: Literal["Saved universe", "Upload", "Research Desk", "Typed"] = "Typed"
    desk_chat: DeskOrigin | None = None  # set when started from a Research Desk answer: step 3 says so
    starting: bool = False  # set while a Start is being dispatched
    starting_at: str | None = None  # when that Start began
    problems: dict[str, str] = {}  # company key -> why its ticker gave no identifier (step 1 shows it)
    identity_applied: str | None = None  # the identity run whose result was read back into `companies`


def is_starting(flow: ArgusFlow) -> bool:
    """A Start is being dispatched. A flag older than a minute is left over from a Start that died: not starting.
    A flag stored without its time (before `starting_at` existed) is as old as the flow's last write."""
    began = datetime.fromisoformat(flow.starting_at or flow.updated_at)
    return flow.starting and datetime.now(UTC) - began < timedelta(seconds=60)


class FlowStore:
    def __init__(self, flows_dir: Path) -> None:
        self.flows_dir = flows_dir
        self._lock = KeyedLock(lambda key: flows_dir / f".{key}.lock")

    def _path(self, flow_id: str) -> Path | None:
        try:
            return self.flows_dir / f"{safe_id(flow_id, label='flow id')}.json"
        except UnsafeIdentifierError:
            return None

    def create(self, principal: Principal) -> ArgusFlow:
        now = now_iso()
        flow = ArgusFlow(flow_id=uuid4().hex, created_at=now, updated_at=now,
                         started_by=principal.user_id, started_by_name=principal.name)
        return self.save(flow)

    def get(self, flow_id: str) -> ArgusFlow | None:
        path = self._path(flow_id)
        if not (path and path.is_file()):
            return None
        flow = ArgusFlow.model_validate_json(read_text_utf8(path))
        for c in flow.companies:  # flows saved before keys were made safe
            c.company_id = safe_key(c.company_id)
        return flow

    def save(self, flow: ArgusFlow) -> ArgusFlow:
        self.flows_dir.mkdir(parents=True, exist_ok=True)
        flow.updated_at = now_iso()
        atomic_write_text(self._path(flow.flow_id), flow.model_dump_json(indent=2))
        return flow

    def list(self) -> list[ArgusFlow]:
        if not self.flows_dir.is_dir():
            return []
        flows = []
        for p in self.flows_dir.glob("*.json"):
            try:
                flows.append(ArgusFlow.model_validate_json(read_text_utf8(p)))
            except (OSError, ValueError):  # one unreadable file must not hide every other flow
                logger.warning("unreadable flow file %s", p.name)
        return sorted(flows, key=lambda f: f.created_at, reverse=True)

    def update(self, flow_id: str, fn: Callable[[ArgusFlow], None]) -> ArgusFlow | None:
        if self._path(flow_id) is None:
            return None
        self.flows_dir.mkdir(parents=True, exist_ok=True)
        with self._lock.acquire(flow_id):
            flow = self.get(flow_id)
            if flow is None:
                return None
            flow.starting = is_starting(flow)  # before the save moves `updated_at`: a dead Start's flag must not look fresh
            fn(flow)
            return self.save(flow)

    def delete(self, flow_id: str, *, only_empty: bool) -> bool | None:
        """Remove a draft: None if missing, False if it may not go. `only_empty`: only one nobody has used yet (no
        companies, still at step 1). Otherwise any flow without a run that is not being started."""
        if self._path(flow_id) is None:
            return None
        with self._lock.acquire(flow_id):
            flow = self.get(flow_id)
            if flow is None:
                return None
            in_use = flow.companies or flow.step > 1 if only_empty else is_starting(flow)
            if flow.run_id or in_use:
                return False
            self._path(flow_id).unlink(missing_ok=True)
            return True
