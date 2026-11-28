"""Shared opaque-box SQL, API, currency, VOICE zero-leakage, and JSONL fixture helpers.

Used across E2E-1 (M1), E2E-2 (M2-M3), and E2E-3 (M4-M5 + T3/T4).
Strictly interacts through public SQL schemas/views, HTTP payloads, and disk fixtures
without coupling to internal ORM classes.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import text

BUILTIN_PROGRAMMES: tuple[str, ...] = (
    "climate",
    "nature",
    "governance",
    "ai",
    "supply_chain",
    "norm_violations",
)

CANONICAL_COALITION_ROLES: tuple[str, ...] = (
    "N/A (Individual)",
    "Lead Engager",
    "Co-Lead",
    "Active Participant",
    "Passive Signatory",
)

EXIT_REASON_CODES: tuple[str, ...] = (
    "objectives_met",
    "below_threshold_divested",
    "unresponsive_exhausted",
    "exclusion_referral",
    "consolidated",
)

STEWARDIQ_TABLE_NAMES: tuple[str, ...] = (
    "stw_programmes",
    "stw_case_programmes",
    "stw_objective_library",
    "stw_programme_expectations",
    "stw_programme_assessments",
    "stw_sector_material_risks",
    "stw_evidence_assessments",
    "stw_validation_events",
    "stw_escalation_changes",
    "stw_objective_vote_links",
    "stw_selection_reviews",
    "stw_programme_lifecycle_events",
    "stw_tier_assignments",
    "stw_policy_versions",
    "stw_notes",
    "stw_triggers",
    "stw_client_exceptions",
    "stw_report_runs",
)

CANONICAL_LAYER_A_EXTERNAL_COLS: tuple[str, ...] = (
    "case_id",
    "company_id",
    "issuer_name",
    "lei",
    "isin",
    "sector",
    "domicile",
    "coverage_tier",
    "selection_date",
    "selection_rule_ref",
    "interaction_class",
    "voice_eligible",
    "collaboration_mode",
    "coalition_name",
    "coalition_role",
    "max_allowed_influence_cap",
    "role_cap_check_pass",
    "current_escalation_step",
    "case_status",
    "objective_id",
    "library_code",
    "esg_pillar",
    "esg_theme",
    "ambition_level",
    "objective_description",
    "house_expectation",
    "current_performance",
    "milestone_progress_pct",
    "objective_status",
    "total_activities",
    "advocacy_activities",
    "last_activity_date",
    "linked_votes_count",
    "votes_against_mgmt",
    "sec_npx_accessions",
    "assessment_id",
    "assessment_date",
    "assessed_by",
    "triad_investor_outputs",
    "triad_company_acknowledgment",
    "triad_verifiable_outcomes",
    "external_confounders",
    "supporting_artifact_ref",
    "influence_rationale",
    "validation_required_l3_plus",
    "validation_status",
    "validator_name",
    "validation_date",
    "reportable_influence_level",
    "reporting_gate_status",
    "derived_voice_category",
    "voice_derivation_formula",
)

CANONICAL_LAYER_A_INTERNAL_COLS: tuple[str, ...] = (
    *CANONICAL_LAYER_A_EXTERNAL_COLS,
    "proposed_influence_level",
)

CANONICAL_HOTSPOT_COLS: tuple[str, ...] = (
    "as_of",
    "company_id",
    "issuer_name",
    "sector",
    "region",
    "aggregated_eur",
    "equity_eur",
    "fixed_income_eur",
    "portfolios_holding",
    "portfolio_ids",
    "waci_tco2e_per_eur_m",
    "financed_emissions_ktco2e",
    "walk_talk_gap",
    "composite_risk_score",
    "coverage_tier",
    "current_escalation_step",
    "is_critical_hotspot",
)

PRESERVED_STEWARDSHIP_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/api/stewardship/streams"),
    ("POST", "/api/stewardship/streams"),
    ("GET", "/api/stewardship/streams/{stream_id}/flow"),
    ("POST", "/api/stewardship/streams/{stream_id}/decisions"),
    ("POST", "/api/stewardship/streams/{stream_id}/build"),
    ("POST", "/api/stewardship/tiers/confirm"),
    ("GET", "/api/stewardship/tiers"),
    ("POST", "/api/stewardship/tiers/bilateral"),
    ("POST", "/api/stewardship/tiers/bilateral/{issuer_id}/withdraw"),
    ("GET", "/api/stewardship/policies/{policy_id}"),
    ("GET", "/api/stewardship/policies/{policy_id}/versions/{version}"),
    ("POST", "/api/stewardship/policies/{policy_id}/versions"),
    ("POST", "/api/stewardship/policies/{policy_id}/activate"),
    ("GET", "/api/stewardship/catalogue"),
    ("GET", "/api/stewardship/universe"),
    ("PUT", "/api/stewardship/universe"),
    ("GET", "/api/stewardship/decision-inputs"),
    ("GET", "/api/stewardship/studio/coverage/inputs"),
    ("POST", "/api/stewardship/studio/coverage/preview"),
    ("POST", "/api/stewardship/studio/voting/preview"),
    ("GET", "/api/stewardship/studio/monitoring/triggers"),
    ("GET", "/api/stewardship/triggers"),
    ("POST", "/api/stewardship/triggers/{trigger_id}/transition"),
    ("POST", "/api/stewardship/studio/monitoring/preview"),
    ("POST", "/api/stewardship/monitoring/open-engagement"),
    ("GET", "/api/stewardship/studio/escalation/recommendations"),
    ("POST", "/api/stewardship/studio/escalation/preview"),
    ("GET", "/api/stewardship/studio/escalation/client-example"),
    ("POST", "/api/stewardship/streams/{stream_id}/studio/escalation/preview"),
    ("POST", "/api/stewardship/streams/{stream_id}/exceptions"),
    ("GET", "/api/stewardship/streams/{stream_id}/report"),
    ("GET", "/api/stewardship/streams/{stream_id}/report.pptx"),
    ("GET", "/api/stewardship/streams/{stream_id}/program"),
    ("POST", "/api/stewardship/streams/{stream_id}/program/simulate"),
    ("PUT", "/api/stewardship/streams/{stream_id}/program"),
    ("GET", "/api/stewardship/streams/{stream_id}/program/proposal.pptx"),
    ("POST", "/api/stewardship/streams/{stream_id}/program/approve"),
    ("GET", "/api/stewardship/streams/{stream_id}/program/monitor"),
    ("POST", "/api/stewardship/streams/{stream_id}/program/runs"),
    ("POST", "/api/stewardship/style/check"),
    ("GET", "/api/stewardship/drafts"),
    ("POST", "/api/stewardship/drafts"),
    ("PUT", "/api/stewardship/drafts/{draft_id}"),
    ("POST", "/api/stewardship/drafts/{draft_id}/approve"),
    ("POST", "/api/stewardship/drafts/{draft_id}/sent"),
    ("GET", "/api/stewardship/tracking"),
    ("POST", "/api/stewardship/tracking/commitments"),
    ("POST", "/api/stewardship/tracking/commitments/{commitment_id}"),
    ("POST", "/api/stewardship/tracking/close"),
    ("GET", "/api/stewardship/tracking/case-study/{company_id}/{issue_id}"),
    ("GET", "/api/stewardship/benchmarks"),
    ("POST", "/api/stewardship/benchmarks"),
)

MASKED_RATIONALE = "Held pending four-eyes validation"
MASKED_FORMULA = "voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)"


def table_columns(conn: Any, table_name: str) -> set[str]:
    """Return the set of column names present on a public Postgres table or view."""
    rows = conn.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = :t"
        ),
        {"t": table_name},
    ).scalars().all()
    return set(rows)


def view_columns(conn: Any, view_name: str) -> list[str]:
    """Return ordered column names for a public Postgres view."""
    rows = conn.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = :v "
            "ORDER BY ordinal_position"
        ),
        {"v": view_name},
    ).scalars().all()
    return list(rows)


def has_table(conn: Any, table_name: str) -> bool:
    """Check whether a base table exists in the public schema."""
    found = conn.execute(
        text(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND table_name = :t"
        ),
        {"t": table_name},
    ).scalar()
    return found is not None


def has_view(conn: Any, view_name: str) -> bool:
    """Check whether a SQL view exists in the public schema."""
    found = conn.execute(
        text(
            "SELECT 1 FROM information_schema.views "
            "WHERE table_schema = 'public' AND table_name = :v"
        ),
        {"v": view_name},
    ).scalar()
    return found is not None


def resolve_col(conn: Any, table_name: str, *candidates: str) -> str:
    """Return the first candidate column present on `table_name`, or fail loudly."""
    cols = table_columns(conn, table_name)
    for name in candidates:
        if name in cols:
            return name
    raise AssertionError(
        f"Expected one of {candidates} on table '{table_name}', found columns: {sorted(cols)}"
    )


def ensure_stewardiq_programmes(conn: Any) -> None:
    """Ensure the 6 built-in programmes exist when seeding non-F06 test fixtures."""
    assert has_table(conn, "stw_programmes"), "Missing required StewardIQ table 'stw_programmes'"
    labels = {
        "climate": "Climate Transition",
        "nature": "Nature & Biodiversity",
        "governance": "Corporate Governance",
        "ai": "AI & Digital Ethics",
        "supply_chain": "Supply Chain & Human Rights",
        "norm_violations": "Norm Violations (UNGC/OECD)",
    }
    for prog_id in BUILTIN_PROGRAMMES:
        conn.execute(
            text(
                "INSERT INTO stw_programmes (programme_id, label, description, active) "
                "VALUES (:pid, :label, :desc, TRUE) ON CONFLICT (programme_id) DO NOTHING"
            ),
            {"pid": prog_id, "label": labels[prog_id], "desc": f"Built-in {prog_id} programme"},
        )


def seed_company(
    conn: Any,
    *,
    name: str,
    country: str = "DE",
    sector: str = "Utilities",
    lei: str | None = None,
    isin: str | None = None,
    company_uuid: uuid.UUID | None = None,
    legacy_stw_id: str | None = None,
) -> uuid.UUID:
    """Insert a canonical `companies` UUID row (+ optional active LEI/ISIN & legacy `stw_companies`)."""
    cid = company_uuid or uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO companies (id, name, country, sector) "
            "VALUES (:id, :name, :country, :sector)"
        ),
        {"id": cid, "name": name, "country": country, "sector": sector},
    )
    if lei:
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value, valid_to) "
                "VALUES (:cid, 'LEI', :val, NULL)"
            ),
            {"cid": cid, "val": lei},
        )
    if isin:
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value, valid_to) "
                "VALUES (:cid, 'ISIN', :val, NULL)"
            ),
            {"cid": cid, "val": isin},
        )
    if has_table(conn, "stw_companies"):
        stw_cid = legacy_stw_id or str(cid)
        conn.execute(
            text(
                "INSERT INTO stw_companies (company_id, source, name, sector) "
                "VALUES (:scid, 'app', :name, :sector) ON CONFLICT (company_id) DO NOTHING"
            ),
            {"scid": stw_cid, "name": name, "sector": sector},
        )
    return cid


def seed_document(
    conn: Any,
    company_uuid: uuid.UUID,
    *,
    doc_id: str | None = None,
    doc_type: str = "annual_report",
    title: str = "Annual Report 2025",
) -> str:
    """Insert a canonical `documents` row anchored to `company_uuid` and return `doc_id`."""
    did = doc_id or f"doc_{uuid.uuid4().hex[:10]}"
    conn.execute(
        text(
            "INSERT INTO documents (doc_id, company_id, doc_type, title, content_key) "
            "VALUES (:did, :cid, :dtype, :title, :ckey)"
        ),
        {"did": did, "cid": company_uuid, "dtype": doc_type, "title": title, "ckey": f"sha_{did}"},
    )
    return did


def seed_field(
    conn: Any,
    field_id: str,
    *,
    kind: str = "extracted",
    name: str | None = None,
    data_type: str = "number",
    version: int = 1,
) -> str:
    """Insert a `fields` + `field_definitions` pair idempotently and return `field_id`."""
    conn.execute(
        text(
            "INSERT INTO fields (field_id, kind) VALUES (:fid, :kind) "
            "ON CONFLICT (field_id) DO NOTHING"
        ),
        {"fid": field_id, "kind": kind},
    )
    conn.execute(
        text(
            "INSERT INTO field_definitions (field_id, version, name, data_type, definition) "
            "VALUES (:fid, :ver, :name, :dtype, CAST(:defn AS jsonb)) "
            "ON CONFLICT (field_id, version) DO NOTHING"
        ),
        {
            "fid": field_id,
            "ver": version,
            "name": name or field_id,
            "dtype": data_type,
            "defn": json.dumps({"description": f"Metric {field_id}"}),
        },
    )
    return field_id


def seed_field_observation(
    conn: Any,
    company_uuid: uuid.UUID,
    field_id: str,
    *,
    canonical_value: float,
    period_end: str = "2025-12-31",
    source_kind: str = "extraction",
    field_version: int = 1,
) -> None:
    """Seed a deterministic `field_observations` row (ensuring field definition exists)."""
    seed_field(conn, field_id, version=field_version)
    conn.execute(
        text(
            "INSERT INTO field_observations "
            "(company_id, field_id, field_version, source_kind, period_end, value, value_state, canonical_value) "
            "VALUES (:cid, :fid, :fver, :skind, :pend, CAST(:val AS jsonb), 'found', :cval)"
        ),
        {
            "cid": company_uuid,
            "fid": field_id,
            "fver": field_version,
            "skind": source_kind,
            "pend": period_end,
            "val": json.dumps(canonical_value),
            "cval": canonical_value,
        },
    )


def seed_holding(
    conn: Any,
    company_uuid: uuid.UUID,
    *,
    portfolio_id: str,
    security_id: str,
    isin: str,
    asset_class: str,
    market_value_eur: float,
    as_of_date: str = "2025-12-31",
    currency: str = "EUR",
) -> None:
    """Seed `portfolios`, `securities`, and `holdings` rows anchored to `company_uuid`."""
    conn.execute(
        text(
            "INSERT INTO portfolios (portfolio_id, name, tags) "
            "VALUES (:pid, :name, '{}') ON CONFLICT (portfolio_id) DO NOTHING"
        ),
        {"pid": portfolio_id, "name": portfolio_id},
    )
    conn.execute(
        text(
            "INSERT INTO securities (security_id, isin, name, asset_class, currency, company_uuid) "
            "VALUES (:sid, :isin, :name, :ac, :ccy, :cuuid) ON CONFLICT (security_id) DO NOTHING"
        ),
        {
            "sid": security_id,
            "isin": isin,
            "name": f"Security {security_id}",
            "ac": asset_class,
            "ccy": currency,
            "cuuid": company_uuid,
        },
    )
    conn.execute(
        text(
            "INSERT INTO holdings "
            "(kind, portfolio_id, security_id, as_of_date, isin, currency, market_value, fx_rate_to_eur, market_value_eur, company_id) "
            "VALUES ('portfolio', :pid, :sid, :asof, :isin, :ccy, :mv, 1.0, :mv, :cuuid)"
        ),
        {
            "pid": portfolio_id,
            "sid": security_id,
            "asof": as_of_date,
            "isin": isin,
            "ccy": currency,
            "mv": market_value_eur,
            "cuuid": company_uuid,
        },
    )


def seed_objective_library_item(
    conn: Any,
    library_code: str = "CLIM-STRAT-01",
    *,
    esg_pillar: str = "Environmental",
    esg_theme: str = "Net Zero Strategy",
    default_ambition: str = "Strategic",
    default_expectation: str = "Publish SBTi-validated net-zero pathway.",
    linked_field_ids: list[str] | None = None,
) -> str:
    """Insert a `stw_objective_library` row idempotently and return `library_code`."""
    assert has_table(conn, "stw_objective_library"), "Missing table 'stw_objective_library'"
    conn.execute(
        text(
            "INSERT INTO stw_objective_library "
            "(library_code, esg_pillar, esg_theme, default_ambition, default_expectation, linked_field_ids, active) "
            "VALUES (:code, :pillar, :theme, :amb, :exp, :fields, TRUE) "
            "ON CONFLICT (library_code) DO NOTHING"
        ),
        {
            "code": library_code,
            "pillar": esg_pillar,
            "theme": esg_theme,
            "amb": default_ambition,
            "exp": default_expectation,
            "fields": linked_field_ids or [],
        },
    )
    return library_code


def seed_engagement(
    conn: Any,
    company_uuid: uuid.UUID,
    *,
    engagement_id: str | None = None,
    interaction_class: str = "Engagement",
    collaboration_mode: str = "Individual",
    coalition_name: str | None = None,
    coalition_role: str = "N/A (Individual)",
    coverage_tier: str = "bilateral",
    case_status: str = "Active",
    current_escalation_step: int = 1,
    selection_date: str = "2025-01-15",
    selection_rule_ref: str = "POL-2.4-R1",
) -> str:
    """Insert an extended `stw_engagements` row anchored to canonical `company_uuid`."""
    cols = table_columns(conn, "stw_engagements")
    required = {
        "company_uuid",
        "interaction_class",
        "collaboration_mode",
        "coalition_role",
        "coverage_tier",
        "case_status",
        "current_escalation_step",
    }
    missing = required - cols
    assert not missing, f"stw_engagements missing M1 StewardIQ columns: {sorted(missing)}"

    eid = engagement_id or f"eng_{uuid.uuid4().hex[:10]}"
    pk_col = resolve_col(conn, "stw_engagements", "engagement_id", "case_id")
    values: dict[str, Any] = {
        pk_col: eid,
        "source": "app",
        "company_uuid": company_uuid,
        "interaction_class": interaction_class,
        "collaboration_mode": collaboration_mode,
        "coalition_name": coalition_name,
        "coalition_role": coalition_role,
        "coverage_tier": coverage_tier,
        "case_status": case_status,
        "current_escalation_step": current_escalation_step,
        "selection_date": selection_date,
        "selection_rule_ref": selection_rule_ref,
    }
    if "company_id" in cols:
        values["company_id"] = str(company_uuid)
    col_names = [c for c in values if c in cols]
    col_sql = ", ".join(col_names)
    param_sql = ", ".join(f":{c}" for c in col_names)
    conn.execute(text(f"INSERT INTO stw_engagements ({col_sql}) VALUES ({param_sql})"), values)
    return eid


def seed_objective(
    conn: Any,
    engagement_id: str,
    *,
    objective_id: str | None = None,
    programme_id: str | None = "climate",
    library_code: str | None = None,
    esg_pillar: str = "Environmental",
    esg_theme: str = "Decarbonisation",
    ambition_level: str = "Strategic",
    objective_description: str = "Adopt validated 2030 Scope 1+2 target",
    house_expectation: str = "45% emissions reduction by 2030 vs 2020 baseline",
    current_performance: str = "22% reduction verified",
    milestone_progress_pct: float = 50.00,
    objective_status: str = "In Progress",
) -> str:
    """Insert an extended `stw_objectives` row and return `objective_id`."""
    cols = table_columns(conn, "stw_objectives")
    required = {
        "esg_pillar",
        "ambition_level",
        "house_expectation",
        "milestone_progress_pct",
        "objective_status",
    }
    missing = required - cols
    assert not missing, f"stw_objectives missing M1 StewardIQ columns: {sorted(missing)}"

    oid = objective_id or f"obj_{uuid.uuid4().hex[:10]}"
    case_fk_col = resolve_col(conn, "stw_objectives", "engagement_id", "case_id")
    values: dict[str, Any] = {
        "objective_id": oid,
        "source": "app",
        case_fk_col: engagement_id,
        "programme_id": programme_id,
        "library_code": library_code,
        "esg_pillar": esg_pillar,
        "esg_theme": esg_theme,
        "ambition_level": ambition_level,
        "objective_description": objective_description,
        "description": objective_description,
        "house_expectation": house_expectation,
        "current_performance": current_performance,
        "milestone_progress_pct": milestone_progress_pct,
        "objective_status": objective_status,
    }
    col_names = [c for c in values if c in cols]
    col_sql = ", ".join(col_names)
    param_sql = ", ".join(f":{c}" for c in col_names)
    conn.execute(text(f"INSERT INTO stw_objectives ({col_sql}) VALUES ({param_sql})"), values)
    return oid


def seed_activity(
    conn: Any,
    engagement_id: str,
    *,
    objective_id: str | None = None,
    activity_id: str | None = None,
    channel: str = "1-on-1 Meeting",
    company_counterparty_level: str = "C-Suite / Executive",
    company_receptiveness: str = "High - Constructive",
    e6_interaction_type: str = "informational",
    workflow_status: str = "logged",
    approved_by: str | None = None,
    logged_by: str = "analyst_1",
    occurred_at: str = "2025-03-10T10:00:00+00:00",
) -> str:
    """Insert an extended `stw_activities` row respecting E6 schema columns."""
    cols = table_columns(conn, "stw_activities")
    required = {"e6_interaction_type", "workflow_status", "approved_by"}
    missing = required - cols
    assert not missing, f"stw_activities missing M1 StewardIQ columns: {sorted(missing)}"

    aid = activity_id or f"act_{uuid.uuid4().hex[:10]}"
    case_fk_col = resolve_col(conn, "stw_activities", "engagement_id", "case_id")
    values: dict[str, Any] = {
        "activity_id": aid,
        "source": "app",
        case_fk_col: engagement_id,
        "objective_id": objective_id,
        "occurred_at": occurred_at,
        "activity_date": occurred_at[:10],
        "channel": channel,
        "company_counterparty_level": company_counterparty_level,
        "company_receptiveness": company_receptiveness,
        "e6_interaction_type": e6_interaction_type,
        "workflow_status": workflow_status,
        "approved_by": approved_by,
        "logged_by": logged_by,
        "summary": f"Activity {aid}",
    }
    col_names = [c for c in values if c in cols]
    col_sql = ", ".join(col_names)
    param_sql = ", ".join(f":{c}" for c in col_names)
    conn.execute(text(f"INSERT INTO stw_activities ({col_sql}) VALUES ({param_sql})"), values)
    return aid


def seed_evidence_assessment(
    conn: Any,
    engagement_id: str,
    objective_id: str,
    *,
    assessment_id: str | None = None,
    assessment_date: str = "2025-04-01",
    assessed_by: str = "analyst_1",
    investor_described_outputs: str = "Presented transition capex analysis to CFO.",
    company_acknowledgment: str = "CFO acknowledged capex alignment gap in Q2 call.",
    verifiable_outcomes: str = "Board approved 2030 capex reallocation disclosure.",
    external_confounders: str = "",
    supporting_artifact_ref: str = "Annual Report 2025 p.42",
    grounded_document_id: str | None = None,
    influence_level: int = 2,
    influence_rationale: str = "Constructive investor dialogue logged.",
    validation_status: str = "Not Required",
    validator_name: str | None = None,
    validation_date: str | None = None,
    validator_comment: str | None = None,
) -> str:
    """Insert an append-only `stw_evidence_assessments` row and return `assessment_id`."""
    assert has_table(conn, "stw_evidence_assessments"), "Missing table 'stw_evidence_assessments'"
    cols = table_columns(conn, "stw_evidence_assessments")
    case_fk_col = resolve_col(conn, "stw_evidence_assessments", "case_id", "engagement_id")
    aid = assessment_id or f"ev_{uuid.uuid4().hex[:10]}"
    values: dict[str, Any] = {
        "assessment_id": aid,
        "objective_id": objective_id,
        case_fk_col: engagement_id,
        "assessment_date": assessment_date,
        "assessed_by": assessed_by,
        "investor_described_outputs": investor_described_outputs,
        "company_acknowledgment": company_acknowledgment,
        "verifiable_outcomes": verifiable_outcomes,
        "external_confounders": external_confounders,
        "supporting_artifact_ref": supporting_artifact_ref,
        "grounded_document_id": grounded_document_id,
        "influence_level": influence_level,
        "influence_rationale": influence_rationale,
        "validation_status": validation_status,
        "validator_name": validator_name,
        "validation_date": validation_date,
        "validator_comment": validator_comment,
    }
    col_names = [c for c in values if c in cols]
    col_sql = ", ".join(col_names)
    param_sql = ", ".join(f":{c}" for c in col_names)
    conn.execute(
        text(f"INSERT INTO stw_evidence_assessments ({col_sql}) VALUES ({param_sql})"),
        values,
    )
    return aid


def seed_vote_chain(
    conn: Any,
    company_uuid: uuid.UUID,
    *,
    meeting_id: str,
    item_id: str,
    decision_id: str,
    vote: str = "AGAINST",
    against_management: bool = True,
    source: str = "sec_npx",
    external_id_prefix: str = "npx",
    sec_npx_accession: str = "0001193125-25-100001",
) -> str:
    """Seed `vote_meetings` -> `vote_items` -> `vote_decisions` linked to `company_uuid`."""
    m_cols = table_columns(conn, "vote_meetings")
    assert "company_uuid" in m_cols, "vote_meetings missing canonical 'company_uuid' column"
    m_vals: dict[str, Any] = {
        "meeting_id": meeting_id,
        "source": source,
        "external_id": f"{external_id_prefix}_m_{meeting_id}",
        "company_id": str(company_uuid),
        "company_uuid": company_uuid,
        "issuer_name": "Seeded Issuer",
        "meeting_date": "2025-05-15T09:00:00+00:00",
        "meeting_type": "AGM",
        "sec_npx_accession": sec_npx_accession,
        "source_accession": sec_npx_accession,
    }
    m_names = [c for c in m_vals if c in m_cols]
    conn.execute(
        text(
            f"INSERT INTO vote_meetings ({', '.join(m_names)}) "
            f"VALUES ({', '.join(':' + c for c in m_names)}) ON CONFLICT (meeting_id) DO NOTHING"
        ),
        m_vals,
    )

    i_cols = table_columns(conn, "vote_items")
    i_vals: dict[str, Any] = {
        "item_id": item_id,
        "source": source,
        "external_id": f"{external_id_prefix}_i_{item_id}",
        "meeting_id": meeting_id,
        "company_uuid": company_uuid,
        "item_number": "14",
        "description": "Approve Climate Transition Plan",
        "proponent": "Management",
        "management_recommendation": "FOR",
    }
    i_names = [c for c in i_vals if c in i_cols]
    conn.execute(
        text(
            f"INSERT INTO vote_items ({', '.join(i_names)}) "
            f"VALUES ({', '.join(':' + c for c in i_names)})"
        ),
        i_vals,
    )

    d_cols = table_columns(conn, "vote_decisions")
    d_vals: dict[str, Any] = {
        "decision_id": decision_id,
        "source": source,
        "external_id": f"{external_id_prefix}_d_{decision_id}",
        "item_id": item_id,
        "company_uuid": company_uuid,
        "vote": vote,
        "against_management": against_management,
        "for_against_management": "AGAINST" if against_management else "FOR",
        "sec_npx_accession": sec_npx_accession,
        "source_accession": sec_npx_accession,
        "decided_by": "approver_1",
    }
    d_names = [c for c in d_vals if c in d_cols]
    conn.execute(
        text(
            f"INSERT INTO vote_decisions ({', '.join(d_names)}) "
            f"VALUES ({', '.join(':' + c for c in d_names)})"
        ),
        d_vals,
    )
    return item_id


def seed_commitment(
    conn: Any,
    engagement_id: str,
    *,
    commitment_id: str | None = None,
    objective_id: str | None = None,
    text_value: str = "Publish validated 2030 transition capex plan",
    status: str = "Monitoring",
    target_date: str | None = "2025-12-31",
    recorded_by: str = "analyst_1",
    watchdog_verdict: str | None = None,
    verified_doc_id: str | None = None,
    verified_xbrl_tag: str | None = None,
    verified_by: str | None = None,
) -> str:
    """Insert a valid `stw_commitments` row using live NOT NULL columns (`source`, `text`, `status`)."""
    assert has_table(conn, "stw_commitments"), "Missing required table 'stw_commitments'"
    cols = table_columns(conn, "stw_commitments")
    case_fk_col = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
    cid = commitment_id or f"cmt_{uuid.uuid4().hex[:10]}"
    values: dict[str, Any] = {
        "commitment_id": cid,
        "source": "app",
        case_fk_col: engagement_id,
        "objective_id": objective_id,
        "text": text_value,
        "status": status,
        "target_date": target_date,
        "recorded_by": recorded_by,
        "watchdog_verdict": watchdog_verdict,
        "verified_doc_id": verified_doc_id,
        "verified_xbrl_tag": verified_xbrl_tag,
        "verified_by": verified_by,
    }
    col_names = [c for c in values if c in cols]
    conn.execute(
        text(
            f"INSERT INTO stw_commitments ({', '.join(col_names)}) "
            f"VALUES ({', '.join(':' + c for c in col_names)})"
        ),
        values,
    )
    return cid


def seed_barrier_fact(
    conn: Any,
    *,
    code: str = "PWR-T2",
    region: str = "European Union",
    fact: str = "storage_gw",
    value: Any = 12.5,
    unit: str | None = "GW",
    quote: str = "Installed grid-scale battery storage reached 12.5 GW.",
    source_key: str | None = "IEA_Energy_Storage",
    entered_by: str = "analyst_1",
    machine_checked: bool = True,
    page: int | None = 1,
    locator: str | None = "Table 1",
    document_id: int | None = None,
) -> int:
    """Insert a valid `barrier_facts` row populating all NOT NULL columns of `arp.db.models.BarrierFact`."""
    assert has_table(conn, "barrier_facts"), "Missing required table 'barrier_facts'"
    return int(
        conn.execute(
            text(
                "INSERT INTO barrier_facts "
                "(code, region, fact, value, unit, quote, page, locator, "
                "source_key, document_id, entered_by, machine_checked) "
                "VALUES (:code, :region, :fact, CAST(:val AS jsonb), :unit, :quote, "
                ":page, :locator, :skey, :doc_id, :eby, :mchk) "
                "RETURNING id"
            ),
            {
                "code": code,
                "region": region,
                "fact": fact,
                "val": json.dumps(value),
                "unit": unit,
                "quote": quote,
                "page": page,
                "locator": locator,
                "skey": source_key,
                "doc_id": document_id,
                "eby": entered_by,
                "mchk": machine_checked,
            },
        ).scalar_one()
    )


def assert_cli_subcommand_registered(cli_runner: Any, subcommand_args: list[str]) -> None:
    """Anchor negative CLI tests by asserting `<subcommand> --help` exits 0 before testing invalid flags."""
    help_res = cli_runner([*subcommand_args, "--help"])
    assert help_res.exit_code == 0, (
        f"Expected CLI subcommand `arp {' '.join(subcommand_args)}` to be registered "
        f"(--help exit={help_res.exit_code}): {help_res.output}"
    )
    assert "No such command" not in help_res.output, (
        f"CLI subcommand `arp {' '.join(subcommand_args)}` missing: {help_res.output}"
    )


def assert_openapi_path_registered(
    client: Any,
    path_template: str,
    *,
    method: str | None = None,
) -> None:
    """Anchor negative HTTP status tests by verifying the route exists in live FastAPI OpenAPI."""
    spec_resp = client.get("/openapi.json")
    assert spec_resp.status_code == 200, f"Failed to fetch /openapi.json: {spec_resp.status_code}"
    paths = spec_resp.json().get("paths", {})
    assert path_template in paths, (
        f"Route {path_template!r} is not registered in FastAPI OpenAPI (prevents vacuous 404 pass)"
    )
    if method is not None:
        assert method.lower() in paths[path_template], (
            f"Route {path_template!r} missing HTTP method {method.upper()} in OpenAPI"
        )


def assert_no_non_eur_currency(payload_or_text: Any) -> None:
    """Architecture Rule R5 guard: assert zero '$' or '£' currency leakage."""
    serialized = payload_or_text if isinstance(payload_or_text, str) else json.dumps(payload_or_text)
    assert "$" not in serialized, f"Non-EUR '$' symbol detected in output: {serialized[:300]}"
    assert "£" not in serialized, f"Non-EUR '£' symbol detected in output: {serialized[:300]}"


def assert_zero_l3_leakage(
    row_dict: dict[str, Any],
    proposed_level: int,
    raw_rationale_marker: str,
    *,
    expected_gate_status: str = "HELD - PENDING VALIDATION",
) -> None:
    """Architecture Rule R7 guard: assert complete external masking for held L3+ VOICE claims."""
    assert "proposed_influence_level" not in row_dict, (
        "External Layer A row MUST NOT expose 'proposed_influence_level'"
    )
    assert row_dict["reportable_influence_level"] is None, (
        f"Held L{proposed_level} leaked reportable_influence_level={row_dict['reportable_influence_level']!r}"
    )
    assert row_dict["reporting_gate_status"] == expected_gate_status, (
        f"Expected gate status {expected_gate_status!r}, got {row_dict['reporting_gate_status']!r}"
    )
    assert row_dict["derived_voice_category"] == "Pending Assessment", (
        f"Expected 'Pending Assessment', got {row_dict['derived_voice_category']!r}"
    )
    assert row_dict["voice_derivation_formula"] == MASKED_FORMULA, (
        f"Expected masked formula, got {row_dict['voice_derivation_formula']!r}"
    )
    assert row_dict["influence_rationale"] == MASKED_RATIONALE, (
        f"Held L{proposed_level} leaked raw rationale: {row_dict['influence_rationale']!r}"
    )
    serialized = json.dumps(row_dict, default=str)
    assert raw_rationale_marker not in serialized, (
        f"Raw rationale marker {raw_rationale_marker!r} leaked into external Layer A row"
    )
    assert re.search(rf"\bL{proposed_level}(?!\+)", str(row_dict["influence_rationale"])) is None, (
        f"Held L{proposed_level} leaked into influence_rationale: {row_dict['influence_rationale']!r}"
    )
    assert re.search(rf"\bL{proposed_level}(?!\+)", str(row_dict["voice_derivation_formula"])) is None, (
        f"Held L{proposed_level} leaked into voice_derivation_formula: {row_dict['voice_derivation_formula']!r}"
    )


def write_legacy_jsonl_fixture(
    base_dir: Path,
    *,
    company_id: str = "comp_rwe",
    issuer_name: str = "RWE AG",
    lei: str = "529900GB7KCA94ACC940",
) -> dict[str, Path]:
    """Create realistic legacy JSONL fixture files for all 6 stewardship logs (F04 / R3)."""
    files: dict[str, tuple[Path, list[dict[str, Any]]]] = {
        "programmes": (
            base_dir / "programmes" / "events.jsonl",
            [
                {
                    "event_id": "prog_evt_01",
                    "programme_id": "climate",
                    "company_id": company_id,
                    "lei": lei,
                    "issuer_name": issuer_name,
                    "action": "INCLUDE",
                    "actor": "analyst_1",
                    "at": "2025-02-01T09:00:00Z",
                }
            ],
        ),
        "tiers": (
            base_dir / "tier_assignments.jsonl",
            [
                {
                    "assignment_id": "tier_01",
                    "company_id": company_id,
                    "lei": lei,
                    "tier": "bilateral",
                    "confirmed_by": "approver_1",
                    "assigned_at": "2025-02-02T10:00:00Z",
                }
            ],
        ),
        "bilateral_picks": (
            base_dir / "bilateral_picks.jsonl",
            [
                {
                    "pick_id": "pick_01",
                    "company_id": company_id,
                    "lei": lei,
                    "tier": "bilateral",
                    "reason": "Top financed emissions hot-spot",
                    "picked_by": "approver_1",
                    "at": "2025-02-02T10:05:00Z",
                }
            ],
        ),
        "policies": (
            base_dir / "policies" / "coverage" / "activations.jsonl",
            [
                {
                    "activation_id": "pol_act_01",
                    "policy_id": "coverage_policy",
                    "version": "v2.4",
                    "domain": "coverage",
                    "status": "active",
                    "graph_json": {"nodes": [], "edges": []},
                    "activated_by": "approver_1",
                    "activated_at": "2025-02-03T11:00:00Z",
                }
            ],
        ),
        "notes": (
            base_dir / "notes" / "notes.jsonl",
            [
                {
                    "note_id": "note_01",
                    "company_id": company_id,
                    "lei": lei,
                    "author": "analyst_1",
                    "body": "CFO confirmed Q3 coal exit timeline update.",
                    "created_at": "2025-02-04T12:00:00Z",
                }
            ],
        ),
        "triggers": (
            base_dir / "triggers" / "events.jsonl",
            [
                {
                    "trigger_id": "trig_01",
                    "company_id": company_id,
                    "lei": lei,
                    "kind": "broken_commitment",
                    "severity": "high",
                    "status": "open",
                    "detail": {"commitment_id": "cmt_01"},
                    "at": "2025-02-05T13:00:00Z",
                }
            ],
        ),
        "selection": (
            base_dir / "selection" / "2025-Q2" / "house.jsonl",
            [
                {
                    "review_id": "sel_rev_01",
                    "company_id": company_id,
                    "lei": lei,
                    "review_type": "initial_inclusion",
                    "exposure_eur_snapshot": 185000000.00,
                    "policy_version": "v2.4",
                    "gorules_recommendation": {"tier": "bilateral", "programmes": ["climate"]},
                    "proposed_tier": "bilateral",
                    "interaction_class": "Engagement",
                    "coalition_role": "Lead Engager",
                    "rationale_memo": "Core European utility climate hot-spot.",
                    "analyst_id": "analyst_1",
                    "four_eyes_required": True,
                    "ratified_by": "approver_1",
                    "review_status": "Ratified",
                    "at": "2025-02-06T14:00:00Z",
                }
            ],
        ),
    }

    written: dict[str, Path] = {}
    for key, (path, records) in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(rec) for rec in records]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written[key] = path
    return written
