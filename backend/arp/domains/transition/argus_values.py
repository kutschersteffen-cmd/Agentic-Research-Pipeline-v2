"""Argus accepted values as Plan Analysis inputs (D21) and AssessmentPlan hydration (Slice 4).

Argus values are the counted current facts (approved, auto-accepted or edited) of the four transition presets,
read from the shared fact store. A company is keyed by its StewardIQ issuer id (`isin_<ISIN>`) where it has an ISIN,
else by its company id.
"""

from __future__ import annotations

from pathlib import PurePath
from typing import Any

from sqlalchemy import select, true

from arp.db import models as m
from arp.domains.argus.public import PRESETS
from arp.domains.transition.engine.models import (
    ActionLever,
    AssessmentPlan,
    BarrierPillar,
    Controllability,
    DependencyAssumption,
    EntityProfile,
    EvidenceRef,
    GovernanceProfile,
    QuantifiedTarget,
    ResourceAllocation,
)
from arp.domains.transition.engine.packs import pack_for_theme
from arp.domains.transition.inputs import COMPANY_FIELDS, stored_inputs
from arp.domains.transition.projects import get_project
from arp.domains.transition.store import NotFound, tx
from arp.transition_data.benchmarks import load_benchmarks, sector_for_isic

TRANSITION_PRESETS = (
    "transition_plan_indicators",
    "sch_transition_capex",
    "sch_transition_plan_actions",
    "sch_transition_delivery_kpis",
)
ACTION_FIELDS = frozenset({
    "ta_action_text",
    "ta_action_id",
    "ta_action_status",
    "ta_action_year",
    "ta_action_region",
    "ta_action_ghg_saving",
    "ta_action_capex_needed",
    "ta_action_capex_allocated",
})
OPERATES_FIELDS: dict[str, str] = {
    "ta_operates_eu": "European Union",
    "ta_operates_us": "United States",
    "ta_operates_cn": "China",
}
COUNTED = (m.FactStatus.APPROVED, m.FactStatus.AUTO_ACCEPTED, m.FactStatus.EDITED)
UNREVIEWED = (m.FactStatus.PENDING_REVIEW, m.FactStatus.HELD)
_BOOLS = {"yes": True, "true": True, "no": False, "false": False}
_SHORT_REGION = {"EU": "European Union", "US": "United States", "CN": "China"}
_US = {"US", "USA", "UNITED STATES"}
_CN = {"CN", "CHN", "CHINA"}
_EU = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
    "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}
_DEFAULT_EVIDENCE = EvidenceRef(
    document_id="argus_fact_store",
    page_number=1,
    verbatim_quote="Hydrated from Argus accepted facts / analyst inputs.",
    confidence=0.9,
    source_tier="primary",
)


def _region(country: str | None) -> str | None:
    c = (country or "").strip().upper()
    if c in _SHORT_REGION:
        return _SHORT_REGION[c]
    if c in _US:
        return "United States"
    if c in _CN:
        return "China"
    if c in _EU:
        return "European Union"
    return country if country in ("European Union", "United States", "China") else None


def _unwrapped(v: Any) -> Any:
    return v["value"] if isinstance(v, dict) and "value" in v else v


def _value(v: Any) -> Any:
    v = _unwrapped(v)
    if isinstance(v, str) and v.strip().lower() in _BOOLS:
        return _BOOLS[v.strip().lower()]
    return v


def _num(v: Any) -> float | None:
    v = _unwrapped(v)
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int | float):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _build_action_levers(action_rows: dict[str, dict[str, Any]], home_region: str | None) -> list[dict[str, Any]]:
    levers: list[dict[str, Any]] = []
    for basis in sorted(action_rows):
        fields = action_rows[basis]
        text = _unwrapped(fields.get("ta_action_text"))
        aid = _unwrapped(fields.get("ta_action_id"))
        raw_region = _unwrapped(fields.get("ta_action_region"))
        region = _region(str(raw_region)) if raw_region else home_region
        saving = _num(fields.get("ta_action_ghg_saving"))
        levers.append({
            "lever_id": basis,
            "name": str(text or aid or basis),
            "action_type": str(aid or "generic"),
            "status": str(_unwrapped(fields.get("ta_action_status")) or "planned"),
            "year": _num(fields.get("ta_action_year")),
            "region": region,
            "expected_impact": saving,
            "promised_abatement_share": saving,
            "capex_needed": _num(fields.get("ta_action_capex_needed")),
            "capex_allocated": _num(fields.get("ta_action_capex_allocated")),
        })
    return levers


def _operating_regions(indicators: dict[str, Any], home_region: str | None) -> list[str]:
    regions = [reg for fid, reg in OPERATES_FIELDS.items() if indicators.get(fid) is True]
    if not regions and home_region:
        return [home_region]
    return regions


def _fetch_fact_rows(
    field_ids: list[str], *, run_id: str | None = None, include_unreviewed: bool = False
) -> tuple[list[Any], dict[Any, tuple[str, str | None, str | None]], dict[Any, str]]:
    f, obs = m.CompanyFact, m.FieldObservation
    statuses = (*COUNTED, *UNREVIEWED) if include_unreviewed else COUNTED
    q = (
        select(f.company_id, f.field_id, f.value, f.period_end, f.basis, f.status, f.observation_id, obs.run_id)
        .outerjoin(obs, obs.id == f.observation_id)
        .where(f.valid_to.is_(None), f.status.in_(statuses), f.field_id.in_(field_ids))
    )
    with tx() as s:
        rows = list(s.execute(q).all())
        if run_id is not None and include_unreviewed:
            rows = [r for r in rows if r.status in COUNTED or r.run_id == run_id]
        if not rows:
            return [], {}, {}
        ids = {r.company_id for r in rows}
        companies = {
            c.id: (c.name, c.isic_code, c.country)
            for c in s.scalars(select(m.Company).where(m.Company.id.in_(ids)))
        }
        isins = dict(
            s.execute(
                select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
                    m.CompanyIdentifier.company_id.in_(ids),
                    m.CompanyIdentifier.scheme == m.IdScheme.ISIN,
                    m.CompanyIdentifier.valid_to.is_(None),
                )
            ).all()
        )
    return rows, companies, isins


def argus_companies(
    field_ids: list[str],
    raw_fields: frozenset[str] = frozenset(),
    *,
    run_id: str | None = None,
    include_unreviewed: bool = False,
) -> dict[str, dict]:
    """issuer ref -> {company, sector, region, operating_regions, indicators, levers} from Argus facts."""
    rows, companies, isins = _fetch_fact_rows(field_ids, run_id=run_id, include_unreviewed=include_unreviewed)
    if not rows:
        return {}
    picked: dict[tuple, Any] = {}
    action_groups: dict[Any, dict[str, dict[str, Any]]] = {}
    sorted_rows = sorted(
        rows,
        key=lambda r: (
            r.status in COUNTED,
            r.period_end is not None,
            r.period_end,
            r.basis == "",
        ),
        reverse=True,
    )
    for r in sorted_rows:
        basis_clean = (r.basis or "").strip()
        if r.field_id in ACTION_FIELDS and basis_clean:
            action_groups.setdefault(r.company_id, {}).setdefault(basis_clean, {}).setdefault(r.field_id, r.value)
        picked.setdefault((r.company_id, r.field_id), r)

    bench = load_benchmarks()
    out: dict[str, dict] = {}
    ref_to_cid: dict[str, Any] = {}
    for (cid, fid), r in picked.items():
        if cid not in companies:
            continue
        name, isic, country = companies[cid]
        ref = f"isin_{isins[cid]}" if cid in isins else str(cid)
        ref_to_cid[ref] = cid
        entry = out.setdefault(
            ref,
            {
                "company": name,
                "sector": sector_for_isic(bench, isic),
                "region": _region(country),
                "operating_regions": [],
                "indicators": {},
                "levers": [],
                "origin": "argus",
                "argus": {},
                "used_unreviewed_facts": False,
            },
        )
        entry["indicators"][fid] = _unwrapped(r.value) if fid in raw_fields else _value(r.value)
        entry["argus"][fid] = {"status": r.status.value, "observation_id": r.observation_id}
        if r.status in UNREVIEWED:
            entry["used_unreviewed_facts"] = True

    for ref, entry in out.items():
        cid = ref_to_cid[ref]
        entry["operating_regions"] = _operating_regions(entry["indicators"], entry["region"])
        if cid in action_groups:
            entry["levers"] = _build_action_levers(action_groups[cid], entry["region"])
    return out


def transition_field_ids() -> list[str]:
    """The fields of the four transition presets: what Plan Analysis, the audit and assessments read from Argus."""
    return [f.field_id for pid in TRANSITION_PRESETS for f in PRESETS[pid]().fields]


def citations(observation_ids: list[int], primary_only: bool = False) -> dict[int, dict]:
    """observation id -> its primary citation (quote, page and the filed document the viewer opens)."""
    if not observation_ids:
        return {}
    c, d = m.ValueCitation, m.Document
    q = (
        select(
            c.observation_id, c.quote, c.page, d.doc_id, d.title, d.doc_type,
            d.local_path, d.source_url, d.universe_id, d.company_id,
        )
        .join(d, d.doc_id == c.doc_id)
        .where(c.observation_id.in_(observation_ids))
        .where(c.role == m.CitationRole.PRIMARY if primary_only else true())
        .order_by(c.role == m.CitationRole.PRIMARY, c.id.desc())
    )
    out: dict[int, dict] = {}
    with tx() as s:
        for r in s.execute(q).all():
            out[r.observation_id] = {
                "quote": r.quote,
                "page": r.page,
                "doc_id": r.doc_id,
                "title": r.title,
                "doc_type": r.doc_type,
                "company_id": r.universe_id or str(r.company_id),
                "source_url": r.source_url,
                "filename": PurePath(r.local_path).name if r.local_path else None,
            }
    return out


def project_companies(
    project_id: str,
    field_ids: list[str] | None = None,
    *,
    run_id: str | None = None,
    include_unreviewed: bool = False,
) -> dict[str, dict]:
    """Argus values overlaid with the project's analyst inputs, field by field (analyst inputs win)."""
    merged = argus_companies(
        field_ids if field_ids is not None else transition_field_ids(),
        run_id=run_id,
        include_unreviewed=include_unreviewed,
    )
    for ref, inputs in stored_inputs(project_id).items():
        base = merged.get(ref, {"indicators": {}, "levers": [], "operating_regions": []})
        given = {k: v for k, v in inputs.items() if v is not None and k not in ("indicators", "levers")}
        entered = inputs.get("indicators") or {}
        combined_ind = {**base.get("indicators", {}), **entered}
        merged[ref] = {
            **base,
            **given,
            "indicators": combined_ind,
            "levers": inputs.get("levers") or base.get("levers") or [],
            "operating_regions": _operating_regions(combined_ind, given.get("region") or base.get("region")),
            "argus": {k: v for k, v in (base.get("argus") or {}).items() if k not in entered},
        }
    for entry in merged.values():
        for k in COMPANY_FIELDS:
            entry.setdefault(k, None)
        entry.setdefault("operating_regions", _operating_regions(entry.get("indicators") or {}, entry.get("region")))
        entry.setdefault("used_unreviewed_facts", False)
    return merged


def _normalize_lever_status(raw: str | None) -> str:
    s = (raw or "planned").strip().lower()
    if s in ("implemented", "on track", "in operation", "completed"):
        return "implemented"
    if s in ("piloting", "in progress", "pilot"):
        return "piloting"
    if s in ("planned", "delayed"):
        return "planned"
    return "unverified"


def _build_plan_targets(values: dict[str, Any], primary_scope: str) -> list[QuantifiedTarget]:
    pct = _num(values.get("ta_target_pct"))
    year = _num(values.get("ta_target_year"))
    if pct is None or year is None or pct <= 0:
        return []
    base_year = int(_num(values.get("ta_target_base_year")) or 2020)
    return [
        QuantifiedTarget(
            target_id="T1",
            scope=primary_scope,
            base_year=max(1990, min(2050, base_year)),
            target_year=max(2020, min(2100, int(year))),
            improvement_pct=max(0.0, min(100.0, pct)),
            uses_external_credits=False,
            third_party_validated=bool(values.get("tp_a_ambition_3") is True or values.get("A_ambition_3") is True),
            evidence=_DEFAULT_EVIDENCE,
        )
    ]


def _build_plan_levers_and_resources(
    raw_levers: list[dict[str, Any]],
    values: dict[str, Any],
    operating_regions: list[str],
    target_id: str,
) -> tuple[list[ActionLever], list[ResourceAllocation]]:
    levers: list[ActionLever] = []
    resources: list[ResourceAllocation] = []
    for idx, lv in enumerate(raw_levers, 1):
        lid = str(lv.get("lever_id") or f"lv_{idx}")
        lv_region = lv.get("region")
        regions = [lv_region] if lv_region else list(operating_regions)
        impact = _num(lv.get("expected_impact") if lv.get("expected_impact") is not None else lv.get("promised_abatement_share"))
        end_yr = int(_num(lv.get("year")) or 2030)
        levers.append(
            ActionLever(
                lever_id=lid,
                name=str(lv.get("name") or f"Lever {idx}"),
                action_type=str(lv.get("action_type") or "generic"),
                linked_target_id=target_id,
                status=_normalize_lever_status(lv.get("status")),  # type: ignore[arg-type]
                expected_impact=impact if impact is not None and impact >= 0 else None,
                start_year=2025,
                end_year=max(2025, min(2100, end_yr)),
                regions=regions,
                criterion_code=lv.get("criterion_code"),
                evidence=_DEFAULT_EVIDENCE,
            )
        )
        allocated = _num(lv.get("capex_allocated"))
        if allocated is not None and allocated > 0:
            resources.append(
                ResourceAllocation(
                    allocation_id=f"res_{lid}",
                    linked_lever_id=lid,
                    spend_type="CapEx",
                    amount=allocated,
                    currency="EUR",
                    period_start=2025,
                    period_end=max(2025, min(2060, end_yr)),
                    is_misaligned=False,
                    evidence=_DEFAULT_EVIDENCE,
                )
            )
    capex_pct = _num(values.get("tc_lowcarbon_capex_share_pct"))
    if not resources and capex_pct is not None and 0.0 <= capex_pct <= 100.0:
        if capex_pct > 0:
            resources.append(
                ResourceAllocation(
                    allocation_id="res_capex_aligned",
                    spend_type="CapEx",
                    amount=capex_pct,
                    currency="EUR",
                    period_start=2025,
                    period_end=2030,
                    taxonomy_aligned=True,
                    is_misaligned=False,
                    evidence=_DEFAULT_EVIDENCE,
                )
            )
        if capex_pct < 100.0:
            resources.append(
                ResourceAllocation(
                    allocation_id="res_capex_misaligned",
                    spend_type="CapEx",
                    amount=round(100.0 - capex_pct, 2),
                    currency="EUR",
                    period_start=2025,
                    period_end=2030,
                    is_misaligned=True,
                    evidence=_DEFAULT_EVIDENCE,
                )
            )
    return levers, resources


def _build_plan_dependencies(values: dict[str, Any], home_region: str | None) -> list[DependencyAssumption]:
    deps: list[DependencyAssumption] = []
    cp = _num(values.get("ta_assumed_carbon_price"))
    if cp is not None:
        deps.append(
            DependencyAssumption(
                dependency_id="dep_carbon_price",
                pillar=BarrierPillar.REGULATION,
                description="Assumed internal carbon price",
                controllability=Controllability.LOW,
                metric_key="carbon_price",
                assumed_value=cp,
                unit="USD/tCO2",
                region=home_region,
                evidence=_DEFAULT_EVIDENCE,
            )
        )
    h2 = _num(values.get("ta_assumed_h2_cost"))
    if h2 is not None:
        deps.append(
            DependencyAssumption(
                dependency_id="dep_h2_cost",
                pillar=BarrierPillar.ECONOMICS,
                description="Assumed green hydrogen cost",
                controllability=Controllability.LOW,
                metric_key="green_h2_cost_usd_kg",
                assumed_value=h2,
                unit="USD/kg H2",
                region=home_region,
                evidence=_DEFAULT_EVIDENCE,
            )
        )
    return deps


def _build_plan_governance(values: dict[str, Any]) -> GovernanceProfile | None:
    oversight = values.get("G_governance_1") is True or values.get("G_gov_1") is True
    approved = values.get("G_governance_2") is True or values.get("G_gov_2") is True
    rem_linked = values.get("G_governance_3") is True or values.get("G_gov_3") is True
    if not (oversight or approved or rem_linked):
        return None
    return GovernanceProfile(
        board_oversight=oversight,
        plan_approved_by_board=approved,
        exec_remuneration_linked_pct=10.0 if rem_linked else 0.0,
        evidence=_DEFAULT_EVIDENCE,
    )


def argus_to_assessment_plan(
    project_id: str,
    issuer_ref: str,
    *,
    run_id: str | None = None,
    include_unreviewed: bool = False,
) -> AssessmentPlan:
    """Hydrate a structured AssessmentPlan from Argus CompanyFacts + project analyst inputs."""
    project = get_project(project_id)
    pack = pack_for_theme(project["theme"])
    companies = project_companies(project_id, run_id=run_id, include_unreviewed=include_unreviewed)
    entry = companies.get(issuer_ref)
    if entry is None:
        raise NotFound(f"no inputs or Argus values for company {issuer_ref}")

    values = entry.get("indicators") or {}
    op_regions = list(entry.get("operating_regions") or [])
    if not op_regions and entry.get("region"):
        op_regions = [entry["region"]]
    baseline_metrics: dict[str, float] = {}
    base_em = _num(values.get("ta_target_base_emissions"))
    if base_em is not None and base_em > 0:
        baseline_metrics[pack.primary_scope] = base_em

    targets = _build_plan_targets(values, pack.primary_scope)
    levers, resources = _build_plan_levers_and_resources(
        entry.get("levers") or [], values, op_regions, targets[0].target_id if targets else "T1"
    )
    return AssessmentPlan(
        topic_id=pack.topic_id,
        entity=EntityProfile(
            entity_id=issuer_ref,
            name=entry.get("company") or issuer_ref,
            sector=entry.get("sector") or "power_and_utilities",
            reporting_year=2025,
            consolidation_boundary="Operational control",
            operating_regions=op_regions,
            baseline_metrics=baseline_metrics,
            baseline_unit=pack.primary_unit,
        ),
        targets=targets,
        levers=levers,
        resources=resources,
        governance=_build_plan_governance(values),
        dependencies=_build_plan_dependencies(values, entry.get("region")),
    )
