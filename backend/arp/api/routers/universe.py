from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from arp.api.deps import read_capped, settings_dep
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError, safe_filename
from arp.schemas.common import CompanyRef
from arp.universe import UniverseRejected, load_company_universe

router = APIRouter(prefix="/api/universe", tags=["universe"])


def _stored_name(safe_name: str, contents: bytes) -> str:
    """`<stem>_<hash of contents><suffix>`: another upload under the same file name is another file, not a
    replacement of the first (saved schedules keep the path they were given)."""
    name = Path(safe_name)
    return f"{name.stem}_{hashlib.sha256(contents).hexdigest()[:10]}{name.suffix}"


@router.post("/upload")
async def upload_universe(file: UploadFile, settings: Settings = Depends(settings_dep)) -> dict:
    """Uploads a company universe CSV/JSON (company_id, name, ticker,
    website, cik, country, sector) and returns its server-side path plus a
    parse summary, so subsequent run-creation calls can reference a large
    universe (up to 4000+ companies) by path instead of inlining it in
    every request body.
    """
    try:
        safe_name = safe_filename(file.filename)
    except UnsafeIdentifierError as exc:
        raise HTTPException(400, str(exc)) from exc
    dest_dir = settings.runs_dir / "_universes"
    dest_dir.mkdir(parents=True, exist_ok=True)
    contents = await read_capped(file, settings)
    dest_path = dest_dir / _stored_name(safe_name, contents)
    # Parse a temp copy first, so a rejected upload leaves no file behind.
    tmp_path = dest_dir / f".{dest_path.name}.part{dest_path.suffix}"
    tmp_path.write_bytes(contents)
    try:
        companies = load_company_universe(tmp_path)
    except UniverseRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)
    dest_path.write_bytes(contents)
    return {"path": str(dest_path), "company_count": len(companies), "sample": [c.model_dump() for c in companies[:5]]}


def save_universe(settings: Settings, companies: list[CompanyRef], name: str) -> dict:
    """Writes a company list as a universe file under runs/_universes."""
    dest_dir = settings.runs_dir / "_universes"
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in name) or "derived"
    text = json.dumps([c.model_dump(mode="json") for c in companies], indent=2)
    # The same list under the same name (e.g. a repeated hand-over) reuses its file instead of adding a copy.
    dest_path = next((p for p in sorted(dest_dir.glob(f"{safe_name}_*.json")) if p.read_text() == text), None)
    if dest_path is None:
        stamp, n = int(time.time()), 1
        dest_path = dest_dir / f"{safe_name}_{stamp}.json"
        while dest_path.exists():  # another list under this name in the same second must not overwrite it
            n += 1
            dest_path = dest_dir / f"{safe_name}_{stamp}-{n}.json"
        dest_path.write_text(text)
    return {"path": str(dest_path), "company_count": len(companies), "sample": [c.model_dump() for c in companies[:5]]}
