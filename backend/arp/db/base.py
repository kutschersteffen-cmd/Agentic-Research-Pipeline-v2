"""Shared SQLAlchemy DeclarativeBase for Postgres ORM models (breaks db.postgres_models <-> db.stewardship_models cycle)."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative metadata for all Postgres tables."""
