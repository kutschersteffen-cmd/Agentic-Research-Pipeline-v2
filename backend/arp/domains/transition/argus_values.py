"""Argus accepted values as Plan Analysis inputs (D21): a project's companies are those with analyst inputs or
Argus values, and analyst inputs win per field.

Argus values are the counted current facts (approved, auto-accepted or edited) of the four transition presets,
read from the shared fact store. A company is keyed by its StewardIQ issuer id (`isin_<ISIN>`, the alphabetically first
current ISIN) where it has one, else by its company id; what was stored under another of its keys (`refs_of`) still applies.
A numeric value is the converted `canonical_value` where the fact has one, never the figure as printed.
"""

from __future__ import annotations

import uuid
from datetime import date
from pathlib import PurePath

from sqlalchemy import select, true

from arp.core.regions import country_code
from arp.db import models as m
from arp.domains.argus.public import PRESETS
from arp.domains.transition.inputs import COMPANY_FIELDS, stored_inputs
from arp.domains.transition.store import tx
from arp.transition_data.benchmarks import load_benchmarks, sector_for_isic

TRANSITION_PRESETS = ("transition_plan_indicators", "sch_transition_capex", "sch_transition_plan_actions",
                      "sch_transition_delivery_kpis")
COUNTED = (m.FactStatus.APPROVED, m.FactStatus.AUTO_ACCEPTED, m.FactStatus.EDITED)
_BOOLS = {"yes": True, "true": True, "no": False, "false": False}
_US = {"US", "USA"}
_CN = {"CN", "CHN"}
_EU = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
       "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}


def _region(country: str | None) -> str | None:
    c = country_code(country)
    if c in _US:
        return "United States"
    if c in _CN:
        return "China"
    return "European Union" if c in _EU else None


def _unwrapped(v):
    return v["value"] if isinstance(v, dict) and "value" in v else v


def _value(v):
    v = _unwrapped(v)
    if isinstance(v, str) and v.strip().lower() in _BOOLS:
        return _BOOLS[v.strip().lower()]
    return v


def _number(r) -> object:
    """The figure a company is scored on: the converted canonical value of a numeric fact (a corrected one is converted
    like an extracted one), else the stored value."""
    return float(r.canonical_value) if r.canonical_value is not None else r.value


def _pick(rows) -> dict[tuple, object]:
    """Per (company, field) the fact of the latest period, a plain basis before a list item, then the lowest basis
    and observation id, so the same data always gives the same fact."""
    best: dict[tuple, tuple] = {}
    for r in rows:
        key = (r.company_id, r.field_id)
        rank = (r.period_end is not None, r.period_end or date.min, r.basis == "")
        cur = best.get(key)
        if cur is None or rank > cur[0] or (rank == cur[0] and (r.basis, r.observation_id) < (cur[1].basis, cur[1].observation_id)):
            best[key] = (rank, r)
    return {k: v[1] for k, v in best.items()}


def _fresh(picked: dict[tuple, object], today: date) -> dict[tuple, object]:
    """Drops facts of a past period whose year is two or more behind the company's newest past period among the picked
    fields: one score must not mix FY2024 emissions with FY2019 capex. Undated and future-dated facts (targets) stay."""
    newest: dict[object, int] = {}
    for (cid, _), r in picked.items():
        if r.period_end is not None and r.period_end <= today:
            newest[cid] = max(newest.get(cid, 0), r.period_end.year)
    return {k: r for k, r in picked.items()
            if r.period_end is None or r.period_end > today or r.period_end.year >= newest[k[0]] - 1}


def argus_companies(field_ids: list[str], raw_fields: frozenset[str] = frozenset()) -> dict[str, dict]:
    """issuer ref -> {company, sector, region, indicators} from the counted current facts of `field_ids`: per field,
    the latest period (plain basis first), not older than a year behind the company's newest. A string such as "yes"
    becomes a bool, except for `raw_fields`, whose values keep their text (an enum value "yes" must stay "yes")."""
    f = m.CompanyFact
    q = (select(f.company_id, f.field_id, f.value, f.canonical_value, f.period_end, f.basis, f.status, f.observation_id)
         .where(f.valid_to.is_(None), f.status.in_(COUNTED), f.field_id.in_(field_ids)))
    with tx() as s:
        rows = s.execute(q).all()
        if not rows:
            return {}
        ids = {r.company_id for r in rows}
        companies = {c.id: (c.name, c.isic_code, c.country)
                     for c in s.scalars(select(m.Company).where(m.Company.id.in_(ids)))}
        isins = _isins(s, ids)
    picked = _fresh(_pick(rows), date.today())
    bench = load_benchmarks()
    out: dict[str, dict] = {}
    for (cid, fid), r in picked.items():
        if cid not in companies:
            continue
        name, isic, country = companies[cid]
        refs = _refs(cid, isins.get(cid, []))
        entry = out.setdefault(refs[0], {"company": name, "sector": sector_for_isic(bench, isic),
                                         "region": _region(country), "indicators": {}, "levers": [], "origin": "argus",
                                         "argus": {}, "aliases": refs[1:]})
        entry["indicators"][fid] = _unwrapped(r.value) if fid in raw_fields else _value(_number(r))
        entry["argus"][fid] = {"status": r.status.value, "observation_id": r.observation_id}
    return out


def _isins(session, company_ids) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, list[str]] = {}
    for cid, value in session.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
            m.CompanyIdentifier.company_id.in_(company_ids), m.CompanyIdentifier.scheme == m.IdScheme.ISIN,
            m.CompanyIdentifier.valid_to.is_(None)).order_by(m.CompanyIdentifier.value)):
        out.setdefault(cid, []).append(value)
    return out


def _refs(company_id, isins: list[str]) -> list[str]:
    """Every key a company can be stored under, the current one first: its first ISIN, else its id; then the rest."""
    return [*(f"isin_{i}" for i in isins), str(company_id)]


def refs_of(ref: str) -> list[str]:
    """`ref` and the other keys of the same company, the company's current key first; just `[ref]` when unknown."""
    with tx() as s:
        if ref.startswith("isin_"):
            cid = s.scalar(select(m.CompanyIdentifier.company_id).where(
                m.CompanyIdentifier.scheme == m.IdScheme.ISIN, m.CompanyIdentifier.value == ref[5:],
                m.CompanyIdentifier.valid_to.is_(None)))
        else:
            try:
                cid = uuid.UUID(ref)
            except ValueError:
                return [ref]
        if cid is None or s.get(m.Company, cid) is None:
            return [ref]
        refs = _refs(cid, _isins(s, [cid]).get(cid, []))
    return refs + ([ref] if ref not in refs else [])


def transition_field_ids() -> list[str]:
    """The fields of the four transition presets: what Plan Analysis, the audit and assessments read from Argus."""
    return [f.field_id for pid in TRANSITION_PRESETS for f in PRESETS[pid]().fields]


def citations(observation_ids: list[int], primary_only: bool = False) -> dict[int, dict]:
    """observation id -> its primary citation (quote, page and the filed document the viewer opens); a fact with
    none falls back to another citation unless `primary_only`."""
    if not observation_ids:
        return {}
    c, d = m.ValueCitation, m.Document
    q = (select(c.observation_id, c.quote, c.page, d.doc_id, d.title, d.doc_type, d.local_path, d.source_url, d.universe_id,
                d.company_id)
         .join(d, d.doc_id == c.doc_id).where(c.observation_id.in_(observation_ids))
         .where(c.role == m.CitationRole.PRIMARY if primary_only else true())
         .order_by(c.role == m.CitationRole.PRIMARY, c.id.desc()))
    out: dict[int, dict] = {}
    with tx() as s:
        for r in s.execute(q).all():  # primary last, so it wins
            out[r.observation_id] = {
                "quote": r.quote, "page": r.page, "doc_id": r.doc_id, "title": r.title, "doc_type": r.doc_type,
                "company_id": r.universe_id or str(r.company_id), "source_url": r.source_url,
                "filename": PurePath(r.local_path).name if r.local_path else None}
    return out


def project_companies(project_id: str, field_ids: list[str] | None = None, raw_fields: frozenset[str] = frozenset()) -> dict[str, dict]:
    """Argus values overlaid with the project's analyst inputs, field by field (analyst inputs win). `argus` keeps
    each Argus-sourced field's fact status and observation id; a field an analyst entered is dropped from it.
    `raw_fields` keep their text, as in `argus_companies`."""
    merged = argus_companies(field_ids if field_ids is not None else transition_field_ids(), raw_fields)
    owner = {alias: ref for ref, entry in merged.items() for alias in entry.get("aliases", [])}  # inputs saved under another key
    # inputs under an alias key first, those under the company's current key last, so the current key wins every field
    for key, inputs in sorted(stored_inputs(project_id).items(), key=lambda kv: (kv[0] in merged, kv[0])):
        ref = key if key in merged else owner.get(key, key)
        base = merged.get(ref, {"indicators": {}, "levers": [], "aliases": []})
        given = {k: v for k, v in inputs.items() if v is not None and k not in ("indicators", "levers")}
        entered = inputs.get("indicators") or {}
        merged[ref] = {**base, **given,
                       "indicators": {**base.get("indicators", {}), **entered},
                       "levers": inputs.get("levers") or base.get("levers") or [],
                       "argus": {k: v for k, v in (base.get("argus") or {}).items() if k not in entered}}
    for entry in merged.values():
        for k in COMPANY_FIELDS:
            entry.setdefault(k, None)
    return merged
