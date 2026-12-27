"""The format Green Bonds data comes in: bonds, pools, figures and dated lists, keyed by ISIN. Every part may be empty."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from arp.domains.argus.green_bonds.model import DocumentKind, Level, Relation, ReportState


def _isin(value: str) -> str:
    """Twelve characters with a correct check digit, in capitals."""
    isin = value.strip().upper()
    if len(isin) != 12 or not isin.isascii() or not isin.isalnum() or not isin[:2].isalpha() or not isin[-1].isdigit():
        raise ValueError(f"{value!r} is not an ISIN")
    digits = "".join(str(int(c, 36)) for c in isin)
    total = sum(sum(divmod(int(d) * (1 + i % 2), 10)) for i, d in enumerate(reversed(digits)))
    if total % 10:
        raise ValueError(f"{value!r} has a wrong check digit")
    return isin


Isin = Annotated[str, AfterValidator(_isin)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class BondEntry(_Strict):
    isin: Isin
    name: str = Field(min_length=1)
    issuer: str = Field(min_length=1)
    currency: Currency
    coupon_pct: float | None = None
    issue_year: int | None = None
    maturity: str | None = None
    issue_size: float | None = Field(default=None, gt=0)
    green_label: str | None = None
    source: str | None = None


class PoolBondEntry(_Strict):
    isin: Isin
    relation: Relation = "covers"
    note: str | None = None


class PoolEntry(_Strict):
    pool_id: str = Field(min_length=1)
    issuer: str = Field(min_length=1)
    name: str = Field(min_length=1)
    level: Level
    report_state: ReportState = "read"
    allocated_share: float = Field(default=1, ge=0, le=1)
    note: str | None = None
    bonds: list[PoolBondEntry] = []


class FigureEntry(_Strict):
    ref: str = Field(min_length=1)
    pool_id: str
    field: str = Field(min_length=1)
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    currency: str | None = None
    year: int | None = None
    yearly: bool | None = None
    timing: str | None = None
    label: str | None = None
    category: str | None = None
    region: str | None = None
    whole_project: bool | None = None
    financing_share: float | None = Field(default=None, gt=0, le=1)
    allocated_amount: float | None = None
    reference_amount: float | None = Field(default=None, gt=0)
    reference_currency: Currency | None = None
    left_out: str | None = None
    document: str = Field(min_length=1)
    document_url: str | None = None
    page: int = Field(ge=1)
    quote: str = Field(description="Empty when the figure was read from a picture on the page.")


class DocumentEntry(_Strict):
    """Kind and date of a document the figures name. A result is released only once every document it counts has both."""

    document: str = Field(min_length=1)
    kind: DocumentKind
    dated: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])(-\d{2})?$", description="Year and month, with the day where the document prints one.")
    note: str | None = None


class PositionEntry(_Strict):
    isin: Isin
    nominal: float = Field(gt=0)
    market_value_eur: float
    price: float | None = None


class ListEntry(_Strict):
    portfolio_id: str = Field(min_length=1)
    portfolio: str = Field(min_length=1)
    as_of_date: date
    volume_eur: float = Field(gt=0, description="The whole portfolio, cash included.")
    eur_per_unit: dict[Currency, Annotated[float, Field(gt=0)]] = {}
    source: str | None = None
    positions: list[PositionEntry] = Field(min_length=1)


class Package(_Strict):
    bonds: list[BondEntry] = []
    pools: list[PoolEntry] = []
    figures: list[FigureEntry] = []
    documents: list[DocumentEntry] = []
    lists: list[ListEntry] = []
