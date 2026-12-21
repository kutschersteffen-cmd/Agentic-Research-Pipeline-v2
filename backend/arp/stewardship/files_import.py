"""Copies the stewardship files older versions kept in the streams folder into Postgres (spec
run-inputs-in-postgres, slices 2 and 3): policy versions and their activation log, outreach drafts, the house universe
setting and the selection logs. A row that exists is skipped, so a second run imports nothing; the files stay where
they are."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.core.atomic_io import read_text_utf8
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import AppLogRowModel as LogRow
from arp.db.postgres_models import StwPolicyActivationModel as Activation
from arp.db.postgres_models import StwPolicyVersionModel as Version
from arp.stewardship.config_store import POLICIES
from arp.stewardship.worklist import CYCLE

SELECTION_KEYS = ("event", "issuer_id", "by", "at", "weights_version")  # a line without one of them is damaged


@dataclass
class Imported:
    versions: int = 0
    activations: int = 0
    drafts: int = 0
    house: int = 0
    selection: int = 0
    skipped: tuple[str, ...] = ()

    def summary(self) -> str:
        return f"imported versions={self.versions} activations={self.activations} drafts={self.drafts} house={self.house} selection={self.selection}"


def _load(path: Path) -> dict:
    return json.loads(read_text_utf8(path))


def _at(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _policies(s: Session, root: Path, out: Imported) -> None:
    """A policy that already has a version or an activation in Postgres is left alone: its history is the database's,
    and file lines would be mixed into it (a file activation would approve content its approver never saw)."""
    skipped: list[str] = []
    folders = sorted(p.name for p in (root / "policies").iterdir() if p.is_dir()) if (root / "policies").is_dir() else []
    for policy_id in folders:
        if policy_id not in POLICIES:
            skipped.append(f"skipped policy {policy_id}: unknown policy")
        elif s.scalar(select(Version.policy_id).where(Version.policy_id == policy_id).limit(1)) or s.scalar(
            select(Activation.policy_id).where(Activation.policy_id == policy_id).limit(1)
        ):
            skipped.append(f"skipped policy {policy_id}: already in Postgres, not imported")
        else:
            _policy(s, root / "policies" / policy_id, policy_id, out)
    out.skipped = tuple(skipped)


def _policy(s: Session, folder: Path, policy_id: str, out: Imported) -> None:
    for path in sorted(folder.glob("v*.json"), key=lambda p: int(p.stem[1:])):
        rec = _load(path)
        row = {"policy_id": policy_id, "version": rec["version"], "note": rec.get("note", ""), "created_by": rec["created_by"], "content": rec["content"]}
        if at := _at(rec.get("created_at")):
            row["created_at"] = at
        s.execute(pg_insert(Version).values(row))
        out.versions += 1
    log = folder / "activations.jsonl"
    for line in read_text_utf8(log).splitlines() if log.is_file() else []:
        if line.strip():
            rec = json.loads(line)
            values = {"policy_id": policy_id, "version": rec["version"], "approved_by": rec["approved_by"]}
            if at := _at(rec.get("approved_at")):
                values["approved_at"] = at
            s.execute(pg_insert(Activation).values(values))
            out.activations += 1


def import_stewardship_files(dsn: str, root: Path) -> Imported:
    out = Imported()
    with Session(get_engine(dsn)) as s, s.begin():
        _policies(s, root, out)
    drafts = JsonDocumentRepo(dsn, "stewardship_drafts")
    for path in sorted((root / "drafts").glob("drf_*.json")) if (root / "drafts").is_dir() else []:
        if re.fullmatch(r"drf_[a-z0-9]+", path.stem):
            out.drafts += drafts.put_if_absent(path.stem, _load(path))
    house = root / "house" / "universe.json"
    if house.is_file():
        out.house += JsonDocumentRepo(dsn, "stewardship_house").put_if_absent("universe", _load(house))
    out.selection = _selection(dsn, root)
    return out


def _selection(dsn: str, root: Path) -> int:
    """`selection/<cycle>/<scope>.jsonl` becomes the rows of log `stewardship_selection` with scope `<cycle>/<scope>`. A
    scope that already has rows is skipped, and so is a damaged line."""
    count = 0
    with Session(get_engine(dsn)) as s, s.begin():
        for path in sorted(root.glob("selection/*/*.jsonl")):
            scope = f"{path.parent.name}/{path.stem}"
            if not CYCLE.fullmatch(path.parent.name) or s.scalar(
                select(LogRow.id).where(LogRow.log == "stewardship_selection", LogRow.scope == scope).limit(1)
            ):
                continue
            events = [e for e in map(_event, read_text_utf8(path).splitlines()) if all(k in e for k in SELECTION_KEYS)]
            if events:
                s.execute(insert(LogRow), [{"log": "stewardship_selection", "scope": scope, "body": e} for e in events])
                count += len(events)
    return count


def _event(line: str) -> dict:
    try:
        row = json.loads(line)
    except ValueError:
        return {}
    return row if isinstance(row, dict) else {}
