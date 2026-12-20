"""Copies the stewardship files older versions kept in the streams folder into Postgres (spec
run-inputs-in-postgres, slice 2): policy versions and their activation log, outreach drafts and the house universe
setting. A row that exists is skipped, so a second run imports nothing; the files stay where they are."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.core.atomic_io import read_text_utf8
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import StwPolicyActivationModel as Activation
from arp.db.postgres_models import StwPolicyVersionModel as Version
from arp.stewardship.config_store import POLICIES


@dataclass
class Imported:
    versions: int = 0
    activations: int = 0
    drafts: int = 0
    house: int = 0

    def summary(self) -> str:
        return f"imported versions={self.versions} activations={self.activations} drafts={self.drafts} house={self.house}"


def _load(path: Path) -> dict:
    return json.loads(read_text_utf8(path))


def _at(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _policies(s: Session, root: Path, out: Imported) -> None:
    for policy_id in POLICIES:
        folder = root / "policies" / policy_id
        for path in sorted(folder.glob("v*.json"), key=lambda p: int(p.stem[1:])) if folder.is_dir() else []:
            rec = _load(path)
            row = {"policy_id": policy_id, "version": rec["version"], "note": rec.get("note", ""), "created_by": rec["created_by"], "content": rec["content"]}
            if at := _at(rec.get("created_at")):
                row["created_at"] = at
            out.versions += len(s.execute(pg_insert(Version).values(row).on_conflict_do_nothing().returning(Version.version)).all())
        log = folder / "activations.jsonl"
        for line in read_text_utf8(log).splitlines() if log.is_file() else []:
            if not line.strip():
                continue
            rec = json.loads(line)
            at = _at(rec.get("approved_at"))
            known = select(Activation.id).where(Activation.policy_id == policy_id, Activation.version == rec["version"],
                                                 Activation.approved_by == rec["approved_by"], Activation.approved_at == at)
            if at is None or s.scalar(known) is None:
                values = {"policy_id": policy_id, "version": rec["version"], "approved_by": rec["approved_by"]}
                s.execute(pg_insert(Activation).values({**values, **({"approved_at": at} if at else {})}))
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
    return out
