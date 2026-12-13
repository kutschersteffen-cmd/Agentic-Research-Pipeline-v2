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
    RunResult,
    ValueCitation,
)
from arp.provider_benchmark.compare import (
    NOT_CLASSIFIABLE,
    ArpCell,
    ArpObs,
    ComparisonRow,
    FieldResult,
    field_result,
    no_result_reason,
    outcome,
    pair,
    settle,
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


def _run_results(session: Session, run_id: str, companies: set) -> dict:
    """The run's result record of each company (its `documents`, `held_documents` and fields' `not_found_reason`)."""
    query = select(RunResult.company_id, RunResult.result).where(RunResult.run_id == run_id, RunResult.company_id.in_(companies))
    return dict(session.execute(query.order_by(RunResult.id)).all())  # the newest record of a company wins


def _with_sources(session: Session, run_id: str, picked: list[ArpObs]) -> dict[int, ArpObs]:
    """The paired observations with their first primary citation and review item key."""
    ids = [o.obs_id for o in picked]
    cited: dict[int, ValueCitation] = {}
    for c in session.scalars(select(ValueCitation).where(
        ValueCitation.observation_id.in_(ids), ValueCitation.role == CitationRole.PRIMARY).order_by(ValueCitation.id)):
        cited.setdefault(c.observation_id, c)
    keys: dict[int, str] = {}
    for obs_id, key in session.execute(
        select(ReviewItemObservation.observation_id, ReviewItem.item_key)
        .join(ReviewItem, ReviewItem.id == ReviewItemObservation.review_item_id)
        .where(ReviewItemObservation.observation_id.in_(ids), ReviewItem.run_id == run_id)
        .order_by(ReviewItem.id)
    ):
        keys.setdefault(obs_id, key)
    sourced = {}
    for o in picked:
        c = cited.get(o.obs_id)
        sourced[o.obs_id] = replace(
            o, page=c.page if c else None, quote=c.quote if c else None, doc_id=c.doc_id if c else None, item_key=keys.get(o.obs_id))
    return sourced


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
    records = _run_results(session, run_id, companies)
    settled = {
        (company, field_id): settle(pair(obs, period_end, reporting_year), records.get(company), field_id)
        for (company, field_id), obs in candidates.items()
    }
    sourced = _with_sources(session, run_id, [o for o, _ in settled.values() if o])
    names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(companies))).all())

    order = {r.provider_code: i for i, r in enumerate(mapped)}
    rows = []
    for (company, provider_field), obs in provider.items():
        m = provider_fields[provider_field]
        found, reason = settled.get((company, m.field_id), (None, no_result_reason(records.get(company), m.field_id)))
        arp = sourced[found.obs_id] if found else None
        value = obs.value if obs.value_state in ("found", "zero") else None
        kind = outcome(value, arp, field_types.get(m.field_id, "string"), m.tolerance_pct, m.scale)
        mark = bm.classes.get(class_key(run_id, str(company), m.provider_code, period_end.isoformat()))
        if kind in NOT_CLASSIFIABLE:  # a row that is no longer a difference carries no class
            mark = None
        rows.append(ComparisonRow(
            company_id=str(company), company_name=names[company], provider_code=m.provider_code, field_id=m.field_id,
            outcome=kind, provider_value=value, provider_unit=obs.unit, arp=_cell(arp),
            arp_reason=reason if kind == "no_result" else None,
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
