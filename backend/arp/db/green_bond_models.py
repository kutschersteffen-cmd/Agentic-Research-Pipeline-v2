"""ORM models of the Green Bonds project: the terms of a bond, what issuers report on their green bonds, the dated lists
of a portfolio, and the calculations made from them. What is held stands in `holdings`."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from arp.db.postgres_models import Base

LEVELS = ("bond", "issue_year", "portfolio")
RELATIONS = ("covers", "older_bond")
CHECK_OUTCOMES = ("confirmed", "looked_again")
REPORT_STATES = ("read", "not_accessible", "not_found")
DOCUMENT_KINDS = ("report", "framework", "review", "annual_report", "other")
FIND_STATES = ("new", "useful", "dismissed")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class BondTerms(Base):
    """The terms of one bond, which no portfolio changes."""

    __tablename__ = "bond_terms"

    security_id: Mapped[str] = mapped_column(Text, ForeignKey("securities.security_id"), primary_key=True)
    coupon_pct: Mapped[float | None] = mapped_column(Float)
    issue_year: Mapped[int | None] = mapped_column(Integer)
    maturity: Mapped[str | None] = mapped_column(Text)  # a date, or `perpetual`
    issue_size: Mapped[float | None] = mapped_column(Float)  # in the currency of the bond
    green_label: Mapped[str | None] = mapped_column(Text)  # who says the bond is green; null while nobody confirmed it
    source: Mapped[str | None] = mapped_column(Text)


class ImpactPool(Base):
    """What one report speaks about: one bond, the bonds of one issue year, or the issuer's whole green portfolio."""

    __tablename__ = "impact_pools"
    __table_args__ = (
        CheckConstraint(_in("level", LEVELS), name="ck_impact_pools_level"),
        CheckConstraint(_in("report_state", REPORT_STATES), name="ck_impact_pools_report_state"),
        Index("ix_impact_pools_company", "company_id"),
    )

    pool_id: Mapped[str] = mapped_column(Text, primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_impact_pools_company_id"))
    name: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)
    report_state: Mapped[str] = mapped_column(Text)
    allocated_share: Mapped[float] = mapped_column(Float, server_default=text("1"))
    note: Mapped[str | None] = mapped_column(Text)


class ImpactPoolBond(Base):
    """A bond the pool covers, or a newer bond of the same framework that the pool does not cover."""

    __tablename__ = "impact_pool_bonds"
    __table_args__ = (
        CheckConstraint(_in("relation", RELATIONS), name="ck_impact_pool_bonds_relation"),
        Index("ix_impact_pool_bonds_security", "security_id"),
    )

    pool_id: Mapped[str] = mapped_column(ForeignKey("impact_pools.pool_id"), primary_key=True)
    security_id: Mapped[str] = mapped_column(Text, ForeignKey("securities.security_id"), primary_key=True)
    relation: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    confirmed_by: Mapped[str | None] = mapped_column(Text)  # who checked that the report belongs to the bond in this way
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImpactFigure(Base):
    """One reported figure with its page and quote. Rows are only added: a correction is the next version of `ref`."""

    __tablename__ = "impact_figures"
    __table_args__ = (
        UniqueConstraint("ref", "version", name="uq_impact_figures_ref_version"),
        CheckConstraint("value IS NOT NULL OR value_text IS NOT NULL", name="ck_impact_figures_value"),
        Index("ix_impact_figures_pool", "pool_id", "field"),
    )

    figure_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ref: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    pool_id: Mapped[str] = mapped_column(ForeignKey("impact_pools.pool_id"))
    field: Mapped[str] = mapped_column(Text)
    value: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(Integer)
    yearly: Mapped[bool | None] = mapped_column(Boolean)
    timing: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(Text)
    whole_project: Mapped[bool | None] = mapped_column(Boolean)
    financing_share: Mapped[float | None] = mapped_column(Float)
    allocated_amount: Mapped[float | None] = mapped_column(Float)
    reference_amount: Mapped[float | None] = mapped_column(Float)
    reference_currency: Mapped[str | None] = mapped_column(Text)
    left_out: Mapped[str | None] = mapped_column(Text)  # why the figure must not be counted
    document: Mapped[str] = mapped_column(Text)
    document_url: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    changed_in_arp: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))  # a person or the second look, not a package
    added_by: Mapped[str] = mapped_column(Text)
    added_at: Mapped[datetime] = _now()


class ImpactFigureCheck(Base):
    """What was found on the report's page about one version of a figure. Rows are only added; a new version of the figure starts unchecked."""

    __tablename__ = "impact_figure_checks"
    __table_args__ = (
        ForeignKeyConstraint(["ref", "version"], ["impact_figures.ref", "impact_figures.version"], name="fk_impact_figure_checks_figure"),
        CheckConstraint(_in("outcome", CHECK_OUTCOMES), name="ck_impact_figure_checks_outcome"),
        Index("ix_impact_figure_checks_figure", "ref", "version"),
    )

    check_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ref: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(Text)  # a person confirmed the figure, or the second look left its account
    note: Mapped[str | None] = mapped_column(Text)
    checked_by: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = _now()


class BondList(Base):
    """What a dated list needs beyond its positions: the volume of the portfolio and the day's exchange rates."""

    __tablename__ = "bond_lists"

    portfolio_id: Mapped[str] = mapped_column(Text, ForeignKey("portfolios.portfolio_id"), primary_key=True)
    as_of_date: Mapped[str] = mapped_column(Text, primary_key=True)
    volume_eur: Mapped[float] = mapped_column(Float)
    eur_per_unit: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[str | None] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)
    added_at: Mapped[datetime] = _now()


class ImpactCalculation(Base):
    """A saved calculation with everything it was made from, so the same result comes out later."""

    __tablename__ = "impact_calculations"
    __table_args__ = (Index("ix_impact_calculations_list", "portfolio_id", "as_of_date"),)

    calculation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    portfolio_id: Mapped[str] = mapped_column(Text, ForeignKey("portfolios.portfolio_id"))
    as_of_date: Mapped[str] = mapped_column(Text)
    inputs: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    saved_by: Mapped[str] = mapped_column(Text)
    saved_at: Mapped[datetime] = _now()
    released_by: Mapped[str | None] = mapped_column(Text)  # an approver who did not save it
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImpactDocument(Base):
    """What kind of document a figure comes from, and its date. The name is the one the figures give."""

    __tablename__ = "impact_documents"
    __table_args__ = (
        CheckConstraint(_in("kind", DOCUMENT_KINDS), name="ck_impact_documents_kind"),
        CheckConstraint(r"dated ~ '^\d{4}-\d{2}(-\d{2})?$'", name="ck_impact_documents_dated"),
    )

    document: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    dated: Mapped[str] = mapped_column(Text)  # year and month, with the day where the document prints one
    note: Mapped[str | None] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)
    added_at: Mapped[datetime] = _now()


class ImpactReportFind(Base):
    """A document the web search found for an issuer. It never becomes a source by itself: a person decides."""

    __tablename__ = "impact_report_finds"
    __table_args__ = (
        UniqueConstraint("company_id", "url", name="uq_impact_report_finds_company_url"),
        CheckConstraint(_in("state", FIND_STATES), name="ck_impact_report_finds_state"),
    )

    find_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_impact_report_finds_company_id"))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default=text("'new'"))
    found_at: Mapped[datetime] = _now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
