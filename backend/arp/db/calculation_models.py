"""The tables of the calculation workbench (spec calculation-workbench): a project's calculations with their drafts, the
released versions, the single cases and the stored results."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, Text, func
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from arp.db.postgres_models import Base


class CalculationModel(Base):
    """One calculation: it fills one result field of a project's main schema or of one add-on. One per project and field while it is not removed."""

    __tablename__ = "calculations"
    __table_args__ = (
        Index("uq_calculations_field", "project_id", "field_id", unique=True, postgresql_where=sql_text("removed_at IS NULL")),
    )

    calculation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.project_id"))
    field_id: Mapped[str] = mapped_column(Text)
    addon_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    name: Mapped[str] = mapped_column(Text)
    rev: Mapped[int] = mapped_column(Integer, server_default=sql_text("1"))
    draft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    suggestion: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    released_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalculationVersion(Base):
    """A released version. Insert-only."""

    __tablename__ = "calculation_versions"

    calculation_id: Mapped[str] = mapped_column(ForeignKey("calculations.calculation_id"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    body: Mapped[dict] = mapped_column(JSONB)
    released_by: Mapped[str] = mapped_column(Text)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CalculationCase(Base):
    """What one company does differently in one year (slice 4)."""

    __tablename__ = "calculation_cases"
    __table_args__ = (
        CheckConstraint("state IN ('suggested', 'proposed', 'approved', 'rejected', 'withdrawn', 'ended')", name="ck_calculation_cases_state"),
        Index("uq_calculation_cases_proposed", "calculation_id", "company_id", "year", unique=True, postgresql_where=sql_text("state = 'proposed'")),
        Index("uq_calculation_cases_approved", "calculation_id", "company_id", "year", unique=True, postgresql_where=sql_text("state = 'approved'")),
    )

    case_id: Mapped[str] = mapped_column(Text, primary_key=True)
    calculation_id: Mapped[str] = mapped_column(ForeignKey("calculations.calculation_id"))
    company_id: Mapped[str] = mapped_column(Text)
    year: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(Text)
    author_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(Text)
    body: Mapped[dict] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalculationResult(Base):
    """What a calculation gave for one company and year. A new row replaces the current one (`replaced_at`), which stays readable."""

    __tablename__ = "calculation_results"
    __table_args__ = (
        Index("uq_calculation_results_current", "calculation_id", "company_id", "year", unique=True, postgresql_where=sql_text("replaced_at IS NULL")),
    )

    result_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    calculation_id: Mapped[str] = mapped_column(ForeignKey("calculations.calculation_id"))
    company_id: Mapped[str] = mapped_column(Text)
    year: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)  # of the formula
    case_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    state: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSONB)
    watched: Mapped[list] = mapped_column(JSONB)  # what every way that was tried read, and what it was
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
