from __future__ import annotations

import functools
import math
import weakref
from typing import Literal

from arp.core.errors import ClientInputError
from arp.platform.llm.base import LLMClient
from arp.research.indirect_exposure.company_mapper import (
    company_nace,
    resolve_company_sector,
)
from arp.research.indirect_exposure.factory import sectors
from arp.research.indirect_exposure.leontief import LeontiefModel
from arp.research.value_chain.model import ValueChain
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.value_chain import LinkRule
from arp.storage.postgres_portfolio_store import portfolio_directories

# Company links to value-chain sectors, written by `arp io links import` and `arp io links classify`.
# docs/superpowers/specs/2026-10-27-value-chain-links-overlays-design.md.


class LinkError(ClientInputError):
    """A rule that cannot be stored; the message says why."""


def company_subject(company_id: str) -> str:
    return f"company:{company_id}"


def _per_build(fn):
    """Caches fn(vc) for as long as that build is alive, so a rebuild frees the old build's lookups with it."""
    cache: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()

    @functools.wraps(fn)
    def cached(vc: ValueChain):
        if vc not in cache:
            cache[vc] = fn(vc)
        return cache[vc]

    return cached


@_per_build
def _node_at(vc: ValueChain) -> dict[tuple[str, str], int]:
    return {(n.region, n.sector): i for i, n in enumerate(vc._nodes) if vc._live[i]}


def company_source(company: CompanyRef, rule: LinkRule | None) -> Literal["nodes", "split", "nace", "llm", "none"]:
    """Which resolution step applies; needs no build, so classify_unlinked can use it."""
    if rule is not None and rule.kind in ("nodes", "split"):
        return rule.kind
    if company_nace(company) is not None:
        return "nace"
    return "llm" if rule is not None else "none"


def _validate_split_sectors(clean: list[dict]) -> None:
    known, seen = set(sectors()), set()
    for p in clean:
        if not p["sectors"]:
            raise LinkError("sectors must not be empty")
    for p in clean:
        for s in p["sectors"]:
            if s not in known:
                raise LinkError(f"unknown sector '{s}'")
    for p in clean:
        for s in p["sectors"]:
            if s in seen:
                raise LinkError(f"duplicate sector '{s}'")
            seen.add(s)


def validate_rule(vc: ValueChain, kind: str, parts: list, *, company: bool) -> list[dict]:
    """The parts as stored; raises LinkError with the first failing check of spec Appendix B, in its order."""
    if kind == "split" and not company:
        raise LinkError("split is for companies only")
    if not 1 <= len(parts) <= 20:
        raise LinkError("1 to 20 parts")
    keys = ("sectors",) if kind == "split" else ("region", "sector")
    clean = []
    for p in parts:
        share = p.get("share")
        if kind == "split":
            names = p.get("sectors")
            shaped = isinstance(names, list) and all(isinstance(s, str) for s in names)
        else:
            shaped = all(isinstance(p.get(k), str) for k in keys)
        if not shaped or isinstance(share, bool) or not isinstance(share, int | float):
            raise LinkError(f"each part needs {', '.join(keys)} and a numeric share")
        clean.append({**{k: p[k] for k in keys}, "share": float(share)})
    if kind == "split":
        _validate_split_sectors(clean)
    elif len({tuple(p[k] for k in keys) for p in clean}) < len(clean):
        raise LinkError("duplicate part")
    if any(not (p["share"] > 0 and math.isfinite(p["share"])) for p in clean):
        raise LinkError("share must be > 0")
    if abs(sum(p["share"] for p in clean) - 1) > 1e-6:
        raise LinkError("shares must sum to 1")
    for p in clean:
        if kind == "nodes" and (p["region"], p["sector"]) not in _node_at(vc):
            raise LinkError(f"unknown node '{p['region']} · {p['sector']}'")
    return clean


def new_rule(kind: str, parts: list[dict], set_by: str) -> LinkRule:
    return LinkRule(kind=kind, parts=parts, set_by=set_by, set_at=now_iso())


# --- Scope 6: the one place the LLM picks a sector ----------------------------


async def classify_unlinked(store, portfolio_id: str, as_of: str, model: LeontiefModel, llm: LLMClient) -> tuple[int, int]:
    """Runs resolve_company_sector on every company held on `as_of` whose link resolves to `none`
    and stores each sector it gets as an `llm` rule. Returns (classified, left unlinked)."""
    securities, companies = portfolio_directories(store)
    held = dict.fromkeys(
        s.company_id for h in store.load_holdings_as_of(as_of, [portfolio_id])
        if (s := securities.get(h.security_id)) and s.company_id in companies
    )
    classified = unlinked = 0
    for company_id in held:
        company = companies[company_id]
        if company_source(company, store.get_link_rule(company_subject(company_id))) != "none":
            continue
        sector, _ = await resolve_company_sector(company, model, llm)
        if sector is None:
            unlinked += 1
            continue
        store.save_link_rule(company_subject(company_id), new_rule("llm", [{"sectors": [sector], "share": 1.0}], "llm"))
        classified += 1
    return classified, unlinked
