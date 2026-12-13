"""Reads a comparison from Postgres: the benchmark's provider load against one Argus run (spec provider-benchmark)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.companies import lookup, resolve
from arp.db.fields import provider_field_id
from arp.db.models import (
    CitationRole,
    Company,
    FieldObservation,
    ProviderMetricCode,
    ReviewItem,
    ReviewItemObservation,
    ValueCitation,
)
from arp.provider_benchmark.compare import (
    ArpCell,
    ArpObs,
    ComparisonRow,
    FieldResult,
    field_result,
    outcome,
    pair,
)
from arp.provider_benchmark.files import Issuer
from arp.provider_benchmark.store import Benchmark, class_key


def _arp_candidates(session: Session, run_id: str, companies: set, field_ids: set[str]) -> dict[tuple, list[ArpObs]]:
    found: dict[tuple, list[ArpObs]] = defaultdict(list)
    query = select(FieldObservation).where(
        FieldObservation.run_id == run_id, FieldObservation.basis == "", FieldObservation.company_id.in_(companies),
        FieldObservation.field_id.in_(field_ids),
    )
    for o in session.scalars(query):
        found[(o.company_id, o.field_id)].append(ArpObs(
            o.id, o.created_at, o.value, None if o.canonical_value is None else float(o.canonical_value), o.unit,
            o.value_state, o.period_end,
        ))
    return found


def _with_sources(session: Session, run_id: str, picked: list[ArpObs]) -> dict[int, ArpObs]:
    """The paired observations with their first primary citation and review item key."""
    ids = [o.obs_id for o in picked]
    cited: dict[int, ValueCitation] = {}
    for c in session.scalars(select(ValueCitation).where(
        ValueCitation.observation_id.in_(ids), ValueCitation.role == CitationRole.PRIMARY).order_by(ValueCitation.id.desc())):
        cited[c.observation_id] = c  # the lowest id is written last, so it wins
    keys: dict[int, str] = {}
    for obs_id, key in session.execute(
        select(ReviewItemObservation.observation_id, ReviewItem.item_key)
        .join(ReviewItem, ReviewItem.id == ReviewItemObservation.review_item_id)
        .where(ReviewItemObservation.observation_id.in_(ids), ReviewItem.run_id == run_id)
        .order_by(ReviewItem.id.desc())
    ):
        keys[obs_id] = key
    return {
        o.obs_id: replace(
            o, page=c.page if c else None, quote=c.quote if c else None, doc_id=c.doc_id if c else None,
            item_key=keys.get(o.obs_id))
        for o in picked
        for c in [cited.get(o.obs_id)]
    }


def _cell(o: ArpObs | None) -> ArpCell | None:
    if o is None:
        return None
    return ArpCell(
        value=o.value, unit=o.unit, value_state=str(o.value_state), period_end=o.period_end.isoformat() if o.period_end else None,
        page=o.page, quote=o.quote, doc_id=o.doc_id, item_key=o.item_key,
    )


def read_comparison(
    session: Session, bm: Benchmark, run_id: str, reporting_year: int | None, period_end: date, field_types: dict[str, str],
) -> tuple[list[FieldResult], list[ComparisonRow]]:
    """One row per (company, confirmed mapped metric) the provider's load holds a value cell for in `period_end`."""
    mapped = [r for r in bm.mapping if r.confirmed and r.field_id]
    provider_fields = {provider_field_id(bm.source_slug, r.provider_code): r for r in mapped}
    provider: dict[tuple, FieldObservation] = {}
    for o in session.scalars(select(FieldObservation).where(
        FieldObservation.load_id == bm.load_id, FieldObservation.basis == "", FieldObservation.period_end == period_end,
        FieldObservation.field_id.in_(provider_fields)).order_by(FieldObservation.created_at, FieldObservation.id)):
        provider[(o.company_id, o.field_id)] = o  # the newest observation of the load wins
    companies = {c for c, _ in provider}
    candidates = _arp_candidates(session, run_id, companies, {r.field_id for r in mapped})
    paired = {key: pair(obs, period_end, reporting_year) for key, obs in candidates.items()}
    sourced = _with_sources(session, run_id, [o for o in paired.values() if o])
    names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(companies))).all())

    order = {r.provider_code: i for i, r in enumerate(mapped)}
    rows = []
    for (company, provider_field), obs in provider.items():
        m = provider_fields[provider_field]
        arp = paired.get((company, m.field_id))
        arp = sourced[arp.obs_id] if arp else None
        mark = bm.classes.get(class_key(run_id, str(company), m.provider_code, period_end.isoformat()))
        value = obs.value if obs.value_state in ("found", "zero") else None
        rows.append(ComparisonRow(
            company_id=str(company), company_name=names[company], provider_code=m.provider_code, field_id=m.field_id,
            outcome=outcome(value, arp, field_types.get(m.field_id, "string"), m.tolerance_pct, m.scale),
            provider_value=value, provider_unit=obs.unit, arp=_cell(arp),
            error_class=mark.error_class if mark else None, stage=mark.stage if mark else None,
        ))
    rows.sort(key=lambda r: (r.company_name, order[r.provider_code]))
    return [field_result(m, rows, bm.pass_agreement, bm.pass_coverage) for m in mapped], rows


def match_issuers(session: Session, issuers: list[Issuer]) -> list[UUID | None]:
    """The register company of each issuer, as the loader matches a provider row without an id scheme of its own
    (mirrors `arp.db.providers._company`, which is private and must not change):
    on the identifiers the register already knows; one that names two companies matches none."""
    return [
        resolve(session, [(s, v) for s, v in i.ids() if lookup(session, s, v)], name="", allow_create=False).company_id
        for i in issuers
    ]


def unregistered_codes(session: Session, source_id: int, codes: list[str]) -> list[str]:
    """The codes the loader left out of the source (its field id belongs to another code)."""
    known = set(session.scalars(select(ProviderMetricCode.provider_code).where(ProviderMetricCode.source_id == source_id)))
    return [c for c in codes if c not in known]
