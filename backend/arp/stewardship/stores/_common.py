"""Shared Postgres session, advisory-lock, actor, and company UUID helpers for StewardIQ stores."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.models import Company, CompanyIdentifier
from arp.db.session import require_dsn
from arp.storage.stewardship_models import StwProgrammeModel
from arp.storage.stewardship_schema import BUILTIN_PROGRAMMES

BUILTIN_PROGRAMME_ORDER: tuple[str, ...] = tuple(row[0] for row in BUILTIN_PROGRAMMES)

BUILTIN_DISPLAY_NAMES: dict[str, str] = {
    "climate": "Climate engagement programme",
    "nature": "Nature engagement programme",
    "governance": "Corporate governance engagement programme",
    "ai": "AI engagement programme",
    "supply_chain": "Supply Chain engagement programme",
    "norm_violations": "Norm Violations engagement programme",
}

BUILTIN_FIR_THEMES: dict[str, str] = {pid: fir_theme for pid, _label, _desc, fir_theme in BUILTIN_PROGRAMMES}


def resolve_dsn(dsn: str | None = None) -> str:
    """Resolve explicit Postgres DSN or fall back to configured ``ARP_POSTGRES_DSN``."""
    return dsn or require_dsn(get_settings())


def advisory_lock(session: Session, key: str) -> None:
    """Acquire a transaction-scoped Postgres advisory lock for atomic check-then-write."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})


def parse_ts(value: str | datetime | None) -> datetime:
    """Parse an ISO-8601 timestamp or return current UTC time (always tz-aware UTC)."""
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(value)
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def fmt_ts(value: datetime | None) -> str | None:
    """Format a datetime as an ISO-8601 UTC string."""
    if value is None:
        return None
    dt = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return dt.isoformat()


def check_actor_not_model(actor: str, *, error_msg: str = "Actor identity is required") -> str:
    """Strip and validate a human actor identifier, rejecting blank strings and reserved ``'model'``."""
    cleaned = (actor or "").strip()
    if not cleaned:
        raise ValueError(error_msg)
    if cleaned.lower() == "model":
        raise ValueError("Reserved actor 'model' is forbidden by Rule R1")
    return cleaned


def policy_scope_for(
    root: Path | None = None,
    *,
    client: bool = False,
    theme: bool = False,
    scope: str | None = None,
) -> str:
    """Map legacy ``PolicyStore(root, client=..., theme=...)`` arguments to canonical Postgres ``scope``."""
    if scope is not None:
        cleaned = scope.strip()
        if cleaned == "house" or cleaned.startswith(("client:", "theme:")):
            return cleaned
        raise ValueError(f"Invalid policy scope: {scope!r}")
    if client:
        name = root.name if root is not None and root.name else "default"
        return f"client:{name}"
    if theme:
        name = root.name if root is not None and root.name else "default"
        return f"theme:{name}"
    return "house"


def resolve_company_uuid(session: Session, issuer_id: str | None) -> uuid.UUID | None:
    """Resolve a canonical ``companies.id`` UUID from a UUID string, legacy_key, or active identifier."""
    if not issuer_id:
        return None
    raw = issuer_id.strip()
    if not raw:
        return None
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        parsed = None
    if parsed is not None:
        found = session.scalar(select(Company.id).where(Company.id == parsed))
        if found is not None:
            return found
    candidates = [raw]
    stripped = raw.removeprefix("isin_")
    if stripped != raw and stripped:
        candidates.append(stripped)
    return session.scalar(
        select(CompanyIdentifier.company_id)
        .where(CompanyIdentifier.value.in_(candidates), CompanyIdentifier.valid_to.is_(None))
        .order_by(CompanyIdentifier.valid_from.desc())
        .limit(1)
    )


def ensure_builtin_programmes(session: Session) -> None:
    """Idempotently ensure all 6 built-in StewardIQ programmes exist in ``stw_programmes``."""
    rows = [
        {
            "programme_id": pid,
            "label": label,
            "description": desc,
            "fir_theme": fir_theme,
            "built_in": True,
            "active": True,
            "created_by": None,
            "extension_metadata": {"display_name": BUILTIN_DISPLAY_NAMES[pid]},
        }
        for pid, label, desc, fir_theme in BUILTIN_PROGRAMMES
    ]
    stmt = pg_insert(StwProgrammeModel).values(rows).on_conflict_do_nothing(index_elements=["programme_id"])
    session.execute(stmt)
