"""The columns of a file (spec `data-hub`, decision 10): which header holds which field. ARP recognises the template's names,
listed synonyms and what a person chose for the same headers before; it asks for a needed column nobody recognised."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.store import Invalid
from arp.holdings import security_master
from arp.holdings.file_source import Mapping, load_mapping
from arp.holdings.validate import REQUIRED, TEMPLATE_COLUMNS
from arp.portfolio.climate.esg_intake import ESG_TEMPLATE_COLUMNS, OPTIONAL_FIELD_IDS, load_esg_mapping

REMEMBERED = "data_hub_columns"
_HOLDER_COLUMN = {"holdings": "portfolio", "index": "index"}  # splits a file into its portfolios or indices

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "isin": ("isin code",),
    "lei": ("lei code", "issuer lei"),
    "name": ("security name", "security", "instrument name", "constituent name", "constituent"),
    "weight": ("weight", "weight %", "weight in %", "weight pct", "index weight", "index weight (%)"),
    "quantity": ("nominal", "units", "number of shares"),
    "shares": ("number of shares", "shares outstanding"),
    "market_value": ("market value in local currency", "market value (local)", "market value local", "mv local"),
    "currency": ("ccy", "local currency"),
    "fx_rate_to_eur": ("fx rate", "fx", "exchange rate", "exchange rate to euro"),
    "price": ("price (local)", "closing price", "close price"),
    "asset_class": ("asset class", "instrument type"),
    "portfolio": ("portfolio id", "portfolio name", "fund"),
    "index": ("index id", "index name"),
    "nace_rev": ("nace revision",),
    "company_id": ("issuer id",),
    "issuer_id": ("company id",),
    "issuer_name": ("issuer", "company name", "company", "name"),
    "climate_scope1_tco2e": ("scope 1", "scope 1 emissions", "scope 1 (tco2e)", "scope 1 tco2e"),
    "climate_scope2_tco2e": ("scope 2", "scope 2 emissions", "scope 2 (tco2e)", "scope 2 tco2e"),
    "climate_scope3_tco2e": ("scope 3", "scope 3 emissions", "scope 3 (tco2e)", "scope 3 tco2e"),
    "climate_carbon_intensity": ("carbon intensity",),
    "climate_evic_eur_m": ("evic (eur m)", "evic eur m", "evic in eur m"),
    "climate_revenue_eur_m": ("revenue (eur m)", "revenue eur m", "revenue in eur m"),
    "climate_green_revenue_pct": ("green revenue (%)", "green revenue %", "green revenue in %"),
}


@dataclass
class Sheet:
    """A file as the checks take it: its columns, and its rows by field."""

    columns: list[views.SheetColumn]
    missing: list[str]  # needed fields no header holds
    mapping: Mapping
    rows: list[tuple[int, dict]]


def fields_of(feed: views.FileFeed) -> list[str]:
    if feed == "security_master":
        return list(security_master.COLUMNS)
    if feed == "esg":
        return list(ESG_TEMPLATE_COLUMNS)
    kind = "portfolio" if feed == "holdings" else "index"
    return [*TEMPLATE_COLUMNS[kind], "asset_class", _HOLDER_COLUMN[feed]]


def _needed(feed: views.FileFeed) -> tuple[str, ...]:
    if feed == "security_master":
        return ("issuer_id",)
    if feed == "esg":
        return tuple(c for c in ESG_TEMPLATE_COLUMNS if c not in OPTIONAL_FIELD_IDS)
    return REQUIRED["portfolio" if feed == "holdings" else "index"]


def template_of(feed: views.FileFeed, provider: str) -> Mapping:
    """The provider's own column names, for the security master the field names."""
    if feed == "security_master":
        return Mapping(provider=feed, columns={c: c for c in security_master.COLUMNS})
    return load_esg_mapping(provider) if feed == "esg" else load_mapping("default")


def recognise(
    feed: views.FileFeed, rows: list[tuple[int, dict]], template: Mapping, remembered: dict[str, str | None],
    now: dict[str, str | None],
) -> Sheet:
    """A person's answer by header, `remembered` or given `now`, wins over what ARP would take."""
    chosen = {**remembered, **now}
    fields, headers = fields_of(feed), list(rows[0][1]) if rows else []
    if unknown := [field for field in chosen.values() if field and field not in fields]:
        raise Invalid(f"Unknown column: {unknown[0]}.")
    by_name = {_plain(name): field for field in fields for name in (*_SYNONYMS.get(field, ()), field, template.columns.get(field, field))}
    of_field = {field: header for header, field in chosen.items() if field and header in headers}
    for header in headers:
        field = by_name.get(_plain(header))
        if field and header not in chosen:
            of_field.setdefault(field, header)
    of_header = {header: field for field, header in of_field.items()}
    columns = [views.SheetColumn(header=h, example=_example(rows, h), field=of_header.get(h), known=h in of_header and h not in now) for h in headers]
    mapping = template.model_copy(update={"columns": of_field})
    return Sheet(columns, [f for f in _needed(feed) if f not in of_field], mapping, rows)


def _plain(header: str) -> str:
    return re.sub(r"[\s_]", "", header).casefold()


def _example(rows: list[tuple[int, dict]], header: str) -> str:
    values = (row.get(header) for _, row in rows[:50])
    return next((str(v)[:60] for v in values if v not in (None, "")), "")


def headers_key(feed: str, headers: list[str]) -> str:
    """The document a person's choice for this feed and set of headers is remembered under."""
    plain = "\n".join(sorted(_plain(h) for h in headers))
    return f"{feed}:{hashlib.sha256(plain.encode()).hexdigest()[:24]}"
