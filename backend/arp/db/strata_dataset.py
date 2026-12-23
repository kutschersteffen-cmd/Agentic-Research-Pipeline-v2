"""STRATA `dataset.json` (spec company-data-model, slice 3), as plain data: the extract that leaves out the
valuations, which company a constituent's financials belong to, and the provider rows they become.
`arp.db.strata_import` does the database work; `backend/scripts/strata_extract.py` writes the extract."""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Callable
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from arp.core.gics import load_gics_reference
from arp.db.companies import normalise_identifier
from arp.db.providers import ProviderRow

_SAMPLE_DIR = Path(__file__).parent.parent / "research" / "standards_mapping" / "sample_data"
VALUATION_KEYS = ("ev_b", "ev_ebit", "mkt_cap_b", "pe_ratio", "price_usd", "chg_1y_pct")
_CONSTITUENT_KEYS = (
    "isin", "name", "country", "weight_pct", "sector", "industry", "nace21", "sec_cik", "ticker", "live_company_id",
)
# fin key -> (metric_code, metric_name)
METRICS = {
    "rev_m": ("revenue", "Revenue"),
    "op_m": ("operating_income", "Operating income"),
    "capex_m": ("capex", "Capex"),
    "rnd_m": ("rnd", "R&D"),
    "fcf_m": ("free_cash_flow", "Free cash flow"),
    "net_debt_m": ("net_debt", "Net debt"),
}
SOURCES = {  # slug -> name; which one a constituent belongs to is `source_slug`
    "strata_sec_xbrl": "SEC XBRL filings",
    "strata_esef_xbrl": "ESEF XBRL filings",
    "strata_jrc": "EU JRC R&D Scoreboard",
}
_STORED_ID = re.compile(r"\bstrata_|\bstrata-(?=pilot\b)")
_SHOWN_FIELD = re.compile(r"\bprov:(sec_xbrl|esef_xbrl|jrc):")
_SHOWN = {**SOURCES, "strata_msci_world": "MSCI World company list", "strata": "Company filings"}


def shown_source(slug: str, name: str | None = None) -> str:
    """The source as a user reads it. The word "Strata" is never shown (Steffen, 2026-12-22), but the slugs hold it and
    databases filled before that date hold it in `data_sources.name`, so the label comes from the slug."""
    return _SHOWN.get(slug, name or slug)


def shown_ids(text: str) -> str:
    """`text` with the stored ids in it (`prov:strata_jrc:revenue`, `strata-pilot`) as a user reads them
    (`prov:jrc:revenue`, `pilot`). Prose is left alone: a filing may speak of "strata"."""
    return _STORED_ID.sub("", text)


def stored_ids(text: str) -> str:
    """The way back of `shown_ids` for a provider field id."""
    return _SHOWN_FIELD.sub(r"prov:strata_\1:", text)


def shown_json(value: Any) -> Any:
    """A read's JSON answer with every id in it as a user reads it: the agent quotes what it reads."""
    if isinstance(value, str):
        return shown_ids(value)
    if isinstance(value, list):
        return [shown_json(v) for v in value]
    if isinstance(value, dict):
        return {shown_ids(k) if isinstance(k, str) else k: shown_json(v) for k, v in value.items()}
    return value


def stored_args(args: dict[str, Any]) -> dict[str, Any]:
    """The arguments of a read with its metric ids as they are stored."""
    out = dict(args)
    if isinstance(out.get("metric_id"), str):
        out["metric_id"] = stored_ids(out["metric_id"])
    if isinstance(out.get("field_ids"), list):
        out["field_ids"] = [stored_ids(v) if isinstance(v, str) else v for v in out["field_ids"]]
    return out


def trim_constituent(c: dict) -> dict:
    out = {k: c[k] for k in _CONSTITUENT_KEYS if k in c}
    if c.get("fin"):
        out["fin"] = {k: v for k, v in c["fin"].items() if k not in VALUATION_KEYS}
    return out


def trim_company(x: dict) -> dict:
    return {"company_id": x["company_id"], "totals": {"period_end": (x.get("totals") or {}).get("period_end")},
            "breakdowns": x.get("breakdowns") or []}


_SUPPLY_RELATIONS = ("CUSTOMER_LINK", "SUPPLIER_FOUNDRY", "PPA_CUSTOMER")
_EDGE_KEYS = ("source_company_id", "source_ticker", "target_company_id", "target_ticker", "relation", "evidence_snippet")


def supply_edges(d: dict, drop: frozenset[tuple[str, str, str]] = frozenset()) -> list[dict]:
    """Decision 3: the customer, foundry and PPA edges, without co-mentions, partners and competitors, and without
    the (source_ticker, target_ticker, relation) triples in `drop` (slice 5b: snippets that are no supply relation)."""
    return [{k: e[k] for k in _EDGE_KEYS} for e in d.get("l2_supply_chain", {}).get("edges", [])
            if e["relation"] in _SUPPLY_RELATIONS and (e["source_ticker"], e["target_ticker"], e["relation"]) not in drop]


def trim_dataset(d: dict, drop_edges: frozenset[tuple[str, str, str]] = frozenset()) -> dict:
    """The extract: the same shape as `dataset.json`, holding only what `import-strata` reads."""
    return {
        "generated_at": d["generated_at"],
        "msci_world": {"constituents": [trim_constituent(c) for c in d["msci_world"]["constituents"]]},
        "companies": [trim_company(x) for x in d.get("companies", [])],
        "l2_supply_chain": {"edges": supply_edges(d, drop_edges)},
    }


def shared_ciks(constituents: list[dict]) -> set[str]:
    counts = Counter(normalise_identifier("CIK", c["sec_cik"]) for c in constituents if c.get("sec_cik"))
    return {cik for cik, n in counts.items() if n > 1}


def has_shared_cik(c: dict, shared: set[str]) -> bool:
    """A CIK that several constituents share names no single company, so it is neither matched nor used for financials."""
    return normalise_identifier("CIK", c.get("sec_cik") or "") in shared


def source_slug(c: dict) -> str | None:
    """The STRATA source a constituent's `fin` comes from, or None when it has no financials."""
    tier = (c.get("fin") or {}).get("fin_tier")
    if tier == "tier2_sec_xbrl" or (tier == "tier1_deep" and c.get("sec_cik")):
        return "strata_sec_xbrl"
    return {"tier1_deep": "strata_esef_xbrl", "tier2_ec_jrc_audited": "strata_jrc"}.get(tier)


def _normalise_label(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\band\b", "", label.lower().replace("&", " ")))


def _gics_2023_names() -> list[tuple[str, str]]:
    with (_SAMPLE_DIR / "gics_2023_aliases.csv").open(newline="") as f:
        return [(r["code"], r["label"]) for r in csv.DictReader(f)]


def gics_codes() -> dict[str, str]:
    """Normalised GICS industry label -> 6-digit code: the reference list plus the 2023 names it lacks."""
    codes = {_normalise_label(e.label): e.code for e in load_gics_reference(_SAMPLE_DIR / "gics_reference_sample.csv")
             if e.level == "industry"}
    codes.update({_normalise_label(label): code for code, label in _gics_2023_names()})
    return codes


@cache
def gics_titles() -> dict[str, str]:
    """GICS code of any level -> its name; a code renamed in 2023 has the new one."""
    return {e.code: e.label for e in load_gics_reference(_SAMPLE_DIR / "gics_reference_sample.csv")} | dict(_gics_2023_names())


def gics_code(codes: dict[str, str], industry: str | None) -> str | None:
    return codes.get(_normalise_label(industry or ""))


def period_end_in(fiscal_year: int, fiscal_year_end: str | None) -> date:
    """Decision 5: the registry's `MM-DD` fiscal year end in that year, else 31 December."""
    month, day = map(int, (fiscal_year_end or "12-31").split("-"))
    try:
        return date(fiscal_year, month, day)
    except ValueError:  # 29 February in a year without one
        return date(fiscal_year, month, 28)


def financial_rows(c: dict, period_end_of: Callable[[int], date]) -> list[ProviderRow]:
    """One row per metric for `fin.fy` and each earlier year; a null or missing value gives no row."""
    fin = c["fin"]
    years = [(fin["fy"], fin)] + [(h["fy"], h) for h in fin.get("history") or [] if h["fy"] != fin["fy"]]
    return [
        ProviderRow([("ISIN", c["isin"])], code, name, "USD million", "number", period_end_of(fy), entry[key])
        for fy, entry in years
        for key, (code, name) in METRICS.items()
        if entry.get(key) is not None
    ]


def segment_rows(c: dict, company: dict) -> list[ProviderRow]:
    """A deep company's revenue breakdown items, at the period end of its totals."""
    end = date.fromisoformat(company["totals"]["period_end"])
    return [
        ProviderRow([("ISIN", c["isin"])], "revenue", "Revenue", "USD million", "number", end,
                    item["value_usd"] / 1_000_000, basis=f"{b['axis_kind']}:{item['name']}")
        for b in company["breakdowns"] if b["metric"] == "revenue"
        for item in b["items"]
    ]
