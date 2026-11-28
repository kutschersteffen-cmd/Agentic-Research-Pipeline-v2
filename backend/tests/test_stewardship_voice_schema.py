"""Integration tests for StewardIQ M1A schema, governance constraints, trigger & 3 SQL views."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from arp.storage.postgres import get_engine
from arp.storage.postgres_models import STEWARDIQ_TABLES, STEWARDSHIP_TABLES
from arp.storage.postgres_schema import ensure_schema, schema_report
from arp.storage.stewardship_models import STEWARDIQ_TABLES as MODELS_STEWARDIQ_TABLES
from arp.storage.stewardship_schema import BUILTIN_PROGRAMMES, seed_builtin_programmes

EXPECTED_EXTERNAL_COLUMNS = [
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
]

EXPECTED_INTERNAL_COLUMNS = [*EXPECTED_EXTERNAL_COLUMNS, "proposed_influence_level"]

EXPECTED_HOTSPOT_COLUMNS = [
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
]


def _seed_company(conn, *, name: str = "RWE AG", sector: str = "Utilities", country: str = "DE") -> uuid.UUID:
    cid = uuid.uuid4()
    conn.execute(
        text("INSERT INTO companies (id, name, sector, country) VALUES (:id, :name, :sector, :country)"),
        {"id": cid, "name": name, "sector": sector, "country": country},
    )
    return cid


def _seed_stw_case(
    conn,
    *,
    case_id: str,
    stw_company_id: str,
    company_uuid: uuid.UUID,
    interaction_class: str = "Engagement",
    collaboration_mode: str = "Individual",
    coalition_role: str = "N/A (Individual)",
    coalition_name: str | None = None,
    coverage_tier: str = "Bilateral",
    case_status: str = "Active",
    escalation_step: int = 1,
) -> None:
    conn.execute(
        text(
            "INSERT INTO stw_companies (company_id, source, company_uuid, name) "
            "VALUES (:cid, 'app', :cuuid, :cid) ON CONFLICT (company_id) DO NOTHING"
        ),
        {"cid": stw_company_id, "cuuid": company_uuid},
    )
    conn.execute(
        text(
            "INSERT INTO stw_engagements ("
            " engagement_id, source, company_id, company_uuid, interaction_class, coverage_tier,"
            " selection_date, selection_rule_ref, collaboration_mode, coalition_name, coalition_role,"
            " case_status, current_escalation_step"
            ") VALUES ("
            " :eid, 'app', :cid, :cuuid, :iclass, :tier,"
            " :sdate, 'RULE-CLIM-01', :cmode, :cname, :crole,"
            " :cstatus, :estep"
            ")"
        ),
        {
            "eid": case_id,
            "cid": stw_company_id,
            "cuuid": company_uuid,
            "iclass": interaction_class,
            "tier": coverage_tier,
            "sdate": date(2026, 1, 15),
            "cmode": collaboration_mode,
            "cname": coalition_name,
            "crole": coalition_role,
            "cstatus": case_status,
            "estep": escalation_step,
        },
    )


def _seed_objective(
    conn,
    *,
    objective_id: str,
    engagement_id: str,
    ambition_level: str = "Strategic",
    description: str = "Phase out coal by 2030",
    esg_pillar: str = "Environmental",
    esg_theme: str = "Climate Transition",
    objective_status: str = "In Progress",
) -> None:
    conn.execute(
        text(
            "INSERT INTO stw_objectives ("
            " objective_id, source, engagement_id, description, esg_pillar, esg_theme,"
            " ambition_level, house_expectation, current_performance, milestone_progress_pct, objective_status"
            ") VALUES ("
            " :oid, 'app', :eid, :desc, :pillar, :theme,"
            " :ambition, 'Coal exit by 2030', '2030 target announced', 75.00, :ostatus"
            ")"
        ),
        {
            "oid": objective_id,
            "eid": engagement_id,
            "desc": description,
            "pillar": esg_pillar,
            "theme": esg_theme,
            "ambition": ambition_level,
            "ostatus": objective_status,
        },
    )


def _insert_evidence(
    conn,
    *,
    assessment_id: str,
    objective_id: str,
    engagement_id: str,
    influence_level: int,
    validation_status: str = "Pending Review",
    assessed_by: str = "alice",
    validator_name: str | None = None,
    external_confounders: str = "EU ETS carbon price and national coal phaseout law.",
    influence_rationale: str = "Confidential L4 rationale noting direct CEO commitment.",
    assessment_date: date = date(2026, 5, 10),
) -> None:
    conn.execute(
        text(
            "INSERT INTO stw_evidence_assessments ("
            " assessment_id, objective_id, engagement_id, assessment_date, assessed_by,"
            " investor_described_outputs, company_acknowledgment, verifiable_outcomes,"
            " external_confounders, supporting_artifact_ref, influence_level, influence_rationale,"
            " validation_status, validator_name"
            ") VALUES ("
            " :aid, :oid, :eid, :adate, :aby,"
            " 'Submitted formal transition dossier', 'CEO acknowledged timeline in Q2 call',"
            " 'Updated 2030 coal exit filing', :conf, 'DOC-2026-01', :lvl, :rat, :vstat, :vname"
            ")"
        ),
        {
            "aid": assessment_id,
            "oid": objective_id,
            "eid": engagement_id,
            "adate": assessment_date,
            "aby": assessed_by,
            "conf": external_confounders,
            "lvl": influence_level,
            "rat": influence_rationale,
            "vstat": validation_status,
            "vname": validator_name,
        },
    )


def test_table_counts_idempotency_replay_and_zero_stewardiq_drift(pg):
    assert len(STEWARDSHIP_TABLES) == 11
    assert len(STEWARDIQ_TABLES) == 18
    assert STEWARDIQ_TABLES == MODELS_STEWARDIQ_TABLES

    ensure_schema(pg)
    second = ensure_schema(pg)
    assert second == {"tables_created": [], "columns_added": [], "steps_applied": []}

    engine = get_engine(pg)
    tables = set(inspect(engine).get_table_names())
    assert set(STEWARDSHIP_TABLES) <= tables
    assert set(STEWARDIQ_TABLES) <= tables

    report = schema_report(pg)
    assert report["current"] is True
    stw_vote_drift = [d for d in report["drift"] if d.startswith(("stw_", "vote_"))]
    assert stw_vote_drift == []

    # Full schema_migrations replay must succeed cleanly even after views exist.
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM schema_migrations"))
    replay = ensure_schema(pg)
    assert "stewardiq_views" in replay["steps_applied"]
    assert "stewardiq_harden_governance_v2" in replay["steps_applied"]
    assert "stewardiq_harden_governance_v3" in replay["steps_applied"]
    assert ensure_schema(pg) == {"tables_created": [], "columns_added": [], "steps_applied": []}


def test_builtin_programmes_seeded_idempotently_and_restored_after_truncate(pg):
    ensure_schema(pg)
    engine = get_engine(pg)
    expected_ids = {row[0] for row in BUILTIN_PROGRAMMES}
    assert expected_ids == {"climate", "nature", "governance", "ai", "supply_chain", "norm_violations"}

    with engine.connect() as conn:
        ids = set(conn.execute(text("SELECT programme_id FROM stw_programmes WHERE built_in = TRUE")).scalars())
    assert ids == expected_ids

    with engine.begin() as conn:
        assert seed_builtin_programmes(conn) == 0

    with engine.begin() as conn:
        conn.execute(text("TRUNCATE stw_programmes CASCADE"))
    assert ensure_schema(pg) == {"tables_created": [], "columns_added": [], "steps_applied": []}

    with engine.connect() as conn:
        restored = set(conn.execute(text("SELECT programme_id FROM stw_programmes WHERE built_in = TRUE")).scalars())
    assert restored == expected_ids


def test_generated_columns_and_collaboration_role_checks(pg):
    ensure_schema(pg)
    engine = get_engine(pg)

    # Confirm all 3 columns are true PostgreSQL STORED generated NOT NULL columns.
    with engine.connect() as conn:
        for tbl, col in (
            ("stw_engagements", "voice_eligible"),
            ("stw_engagements", "max_allowed_influence"),
            ("stw_evidence_assessments", "validation_required"),
        ):
            row = conn.execute(
                text(
                    "SELECT a.attgenerated, a.attnotnull "
                    "FROM pg_attribute a "
                    "JOIN pg_class c ON c.oid = a.attrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = current_schema() AND c.relname = :t AND a.attname = :c AND NOT a.attisdropped"
                ),
                {"t": tbl, "c": col},
            ).one()
            assert row == ("s", True), f"{tbl}.{col} must be STORED NOT NULL generated column"

    expected_caps = [
        ("c_solo", "Engagement", "Individual", "N/A (Individual)", True, 5),
        ("c_lead", "Engagement", "Collaborative", "Lead Engager", True, 5),
        ("c_colead", "Engagement", "Collaborative", "Co-Lead", True, 5),
        ("c_active", "Engagement", "Collaborative", "Active Participant", True, 4),
        ("c_passive", "Engagement", "Collaborative", "Passive Signatory", True, 2),
        ("c_dialogue", "Dialogue", "Individual", "N/A (Individual)", False, 5),
    ]
    with engine.begin() as conn:
        cid = _seed_company(conn)
        for case_id, iclass, cmode, crole, exp_eligible, exp_cap in expected_caps:
            _seed_stw_case(
                conn,
                case_id=case_id,
                stw_company_id="stw_co_1",
                company_uuid=cid,
                interaction_class=iclass,
                collaboration_mode=cmode,
                coalition_role=crole,
            )
            got = conn.execute(
                text("SELECT voice_eligible, max_allowed_influence FROM stw_engagements WHERE engagement_id = :eid"),
                {"eid": case_id},
            ).one()
            assert got == (exp_eligible, exp_cap)

    # Cross-column CHECK: Individual cannot carry a coalition role; Collaborative cannot be N/A (Individual).
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _seed_stw_case(
            conn,
            case_id="c_bad_1",
            stw_company_id="stw_co_1",
            company_uuid=cid,
            collaboration_mode="Individual",
            coalition_role="Lead Engager",
        )

    with pytest.raises(IntegrityError), engine.begin() as conn:
        _seed_stw_case(
            conn,
            case_id="c_bad_2",
            stw_company_id="stw_co_1",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="N/A (Individual)",
        )


def test_evidence_role_cap_trigger_and_l3_four_eyes_checks(pg):
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        cid = _seed_company(conn)
        _seed_stw_case(
            conn,
            case_id="e_passive",
            stw_company_id="stw_1",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Passive Signatory",
        )
        _seed_stw_case(
            conn,
            case_id="e_active",
            stw_company_id="stw_1",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Active Participant",
        )
        _seed_stw_case(
            conn,
            case_id="e_lead",
            stw_company_id="stw_1",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Lead Engager",
        )
        _seed_objective(conn, objective_id="o_passive", engagement_id="e_passive")
        _seed_objective(conn, objective_id="o_active", engagement_id="e_active")
        _seed_objective(conn, objective_id="o_lead", engagement_id="e_lead")

    # Passive Signatory: L2 succeeds (validation_required=False), L3 blocked on INSERT and on UPDATE.
    with engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_p2",
            objective_id="o_passive",
            engagement_id="e_passive",
            influence_level=2,
            validation_status="Not Required",
            external_confounders="",
        )
        val_req = conn.execute(
            text("SELECT validation_required FROM stw_evidence_assessments WHERE assessment_id = 'ev_p2'")
        ).scalar_one()
        assert val_req is False

    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(conn, assessment_id="ev_p3", objective_id="o_passive", engagement_id="e_passive", influence_level=3)

    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE stw_evidence_assessments "
                "SET influence_level = 3, validation_status = 'Pending Review', external_confounders = 'Market shift' "
                "WHERE assessment_id = 'ev_p2'"
            )
        )

    # Active Participant: L4 allowed (validation_required=True), L5 blocked.
    with engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_a4",
            objective_id="o_active",
            engagement_id="e_active",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
        )
        val_req = conn.execute(
            text("SELECT validation_required FROM stw_evidence_assessments WHERE assessment_id = 'ev_a4'")
        ).scalar_one()
        assert val_req is True

    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(conn, assessment_id="ev_a5", objective_id="o_active", engagement_id="e_active", influence_level=5)

    # Lead Engager: L5 allowed.
    with engine.begin() as conn:
        _insert_evidence(conn, assessment_id="ev_l5", objective_id="o_lead", engagement_id="e_lead", influence_level=5)

    # L3+ blank/whitespace external_confounders rejected.
    for blank in ("", "   "):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            _insert_evidence(
                conn,
                assessment_id=f"ev_blank_{len(blank)}",
                objective_id="o_lead",
                engagement_id="e_lead",
                influence_level=3,
                external_confounders=blank,
            )

    # L3+ validation_status = 'Not Required' rejected.
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_notreq",
            objective_id="o_lead",
            engagement_id="e_lead",
            influence_level=3,
            validation_status="Not Required",
        )

    # Four-Eyes self-approval rejected (case + whitespace insensitive).
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_self",
            objective_id="o_lead",
            engagement_id="e_lead",
            influence_level=3,
            assessed_by="alice",
            validator_name="  ALICE ",
            validation_status="Approved",
        )

    # Reserved 'model' user rejected for both assessor and validator.
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_model_a",
            objective_id="o_lead",
            engagement_id="e_lead",
            influence_level=2,
            validation_status="Not Required",
            assessed_by=" Model ",
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_model_v",
            objective_id="o_lead",
            engagement_id="e_lead",
            influence_level=3,
            assessed_by="alice",
            validator_name="model",
            validation_status="Approved",
        )


def test_activities_e6_lifecycle_terminate_policy_four_eyes_and_assessments(pg):
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        cid = _seed_company(conn)
        _seed_stw_case(conn, case_id="e_gov", stw_company_id="stw_g", company_uuid=cid)

        # E6 gate: advocacy_pressure draft allowed without approved_by.
        conn.execute(
            text(
                "INSERT INTO stw_activities (activity_id, source, engagement_id, e6_interaction_type, workflow_status) "
                "VALUES ('act_draft', 'app', 'e_gov', 'advocacy_pressure', 'draft')"
            )
        )
        # E6 gate: informational logged allowed without approved_by.
        conn.execute(
            text(
                "INSERT INTO stw_activities (activity_id, source, engagement_id, e6_interaction_type, workflow_status) "
                "VALUES ('act_info', 'app', 'e_gov', 'informational', 'logged')"
            )
        )

    for status in ("approved", "sent", "logged"):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_activities (activity_id, source, engagement_id, e6_interaction_type, workflow_status) "
                    "VALUES (:aid, 'app', 'e_gov', 'advocacy_pressure', :st)"
                ),
                {"aid": f"act_bad_{status}", "st": status},
            )
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_activities ("
                    " activity_id, source, engagement_id, e6_interaction_type, workflow_status, approved_by"
                    ") VALUES (:aid, 'app', 'e_gov', 'advocacy_pressure', :st, 'head_of_stewardship')"
                ),
                {"aid": f"act_ok_{status}", "st": status},
            )

    # Lifecycle TERMINATE requires structured exit_reason_code (all 5 valid codes accepted).
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events ("
                " lifecycle_event_id, company_uuid, programme_id, action, actor_id"
                ") VALUES ('le_bad_null', :cid, 'climate', 'TERMINATE', 'alice')"
            ),
            {"cid": cid},
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events ("
                " lifecycle_event_id, company_uuid, programme_id, action, exit_reason_code, actor_id"
                ") VALUES ('le_bad_code', :cid, 'climate', 'TERMINATE', 'other_invalid', 'alice')"
            ),
            {"cid": cid},
        )

    valid_exit_codes = (
        "objectives_met",
        "below_threshold_divested",
        "unresponsive_exhausted",
        "exclusion_referral",
        "consolidated",
    )
    with engine.begin() as conn:
        for idx, code in enumerate(valid_exit_codes):
            conn.execute(
                text(
                    "INSERT INTO stw_programme_lifecycle_events ("
                    " lifecycle_event_id, review_id, company_uuid, programme_id, action, exit_reason_code, actor_id, validator_id"
                    ") VALUES (:lid, NULL, :cid, 'climate', 'TERMINATE', :code, 'alice', 'bob')"
                ),
                {"lid": f"le_ok_{idx}", "cid": cid, "code": code},
            )

    # Policy versions Four-Eyes CHECK (case/whitespace self-activation rejected; different user & theme owner_edit allowed).
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, is_active"
                ") VALUES ('pv_self', 'house', 'coverage_rules', 1, '{}'::jsonb, 'alice', '  ALICE ', TRUE)"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, is_active"
                ") VALUES ('pv_model', 'house', 'coverage_rules', 2, '{}'::jsonb, 'alice', 'model', TRUE)"
            )
        )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, is_active"
                ") VALUES ('pv_ok', 'house', 'coverage_rules', 1, '{}'::jsonb, 'alice', 'bob', TRUE)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, activation_path, is_active"
                ") VALUES ('pv_theme_owner', 'theme:climate', 'theme_standards', 1, '{}'::jsonb,"
                " 'alice', 'alice', 'owner_edit', TRUE)"
            )
        )

    # Programme assessments: canonical uppercase source_kind, status, and live FKs (companies, fields, documents, runs).
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO fields (field_id, kind) VALUES ('coal_exit_year', 'extracted')"))
        conn.execute(
            text(
                "INSERT INTO documents (doc_id, company_id, doc_type, title, content_key) "
                "VALUES ('doc_rwe_2026', :cid, 'annual_report', 'RWE Annual Report 2026', 'sha256:rwe2026')"
            ),
            {"cid": cid},
        )
        conn.execute(
            text("INSERT INTO runs (run_id, run_type, status) VALUES ('run_2026_01', 'extraction', 'completed')")
        )
        conn.execute(
            text(
                "INSERT INTO stw_programme_expectations ("
                " expectation_id, programme_id, title, expectation_rule, ambition_level,"
                " extraction_schema_id, extraction_schema_version, linked_field_id"
                ") VALUES ("
                " 'EXP-CLIM-01', 'climate', 'Coal phase-out <= 2030', 'year <= 2030', 'Strategic',"
                " 'climate_transition_v1', 1, 'coal_exit_year'"
                ")"
            )
        )
        conn.execute(
            text(
                "INSERT INTO stw_programme_assessments ("
                " assessment_id, company_uuid, expectation_id, status, source_kind,"
                " observed_value, extraction_run_id, source_document_id, assessed_by"
                ") VALUES ("
                " 'pa_1', :cid, 'EXP-CLIM-01', 'Met', 'EXTRACTION',"
                " '2030', 'run_2026_01', 'doc_rwe_2026', 'alice'"
                ")"
            ),
            {"cid": cid},
        )

    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_assessments ("
                " assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by"
                ") VALUES ('pa_bad_src', :cid, 'EXP-CLIM-01', 'Met', 'extraction', 'alice')"
            ),
            {"cid": cid},
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_assessments ("
                " assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by"
                ") VALUES ('pa_bad_status', :cid, 'EXP-CLIM-01', 'Unknown', 'MANUAL', 'alice')"
            ),
            {"cid": cid},
        )


def test_voice_layer_a_views_masking_columns_and_anti_cartesian(pg):
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.connect() as conn:
        ext_cols = list(
            conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'v_voice_layer_a_external' "
                    "ORDER BY ordinal_position"
                )
            ).scalars()
        )
        int_cols = list(
            conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'v_voice_layer_a_internal_audit' "
                    "ORDER BY ordinal_position"
                )
            ).scalars()
        )
    assert len(ext_cols) == 52
    assert ext_cols == EXPECTED_EXTERNAL_COLUMNS
    assert len(int_cols) == 53
    assert int_cols == EXPECTED_INTERNAL_COLUMNS

    with engine.begin() as conn:
        cid = _seed_company(conn, name="RWE AG", sector="Utilities", country="DE")
        # Two active ISINs + one active LEI to prove anti-Cartesian deduplication.
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value) VALUES "
                "(:cid, 'LEI', '529900GB7KCA94ACC940'), "
                "(:cid, 'ISIN', 'DE0007037129'), "
                "(:cid, 'ISIN', 'US74975E3035')"
            ),
            {"cid": cid},
        )

        # Case 1: Engagement with 6 objectives covering Held L4, Revision Requested L3, Unscored,
        # Approved L4 Strategic, Approved L4 Transparency, and L2 Signal.
        _seed_stw_case(conn, case_id="case_eng", stw_company_id="stw_rwe", company_uuid=cid)
        _seed_objective(conn, objective_id="obj_held", engagement_id="case_eng", ambition_level="Strategic")
        _seed_objective(conn, objective_id="obj_rev", engagement_id="case_eng", ambition_level="Operational")
        _seed_objective(conn, objective_id="obj_unscored", engagement_id="case_eng", ambition_level="Strategic")
        _seed_objective(conn, objective_id="obj_trans", engagement_id="case_eng", ambition_level="Strategic")
        _seed_objective(conn, objective_id="obj_contrib", engagement_id="case_eng", ambition_level="Transparency")
        _seed_objective(conn, objective_id="obj_signal", engagement_id="case_eng", ambition_level="Operational")

        # 3 activities on obj_held (2 advocacy, 1 informational).
        conn.execute(
            text(
                "INSERT INTO stw_activities ("
                " activity_id, source, engagement_id, objective_id, activity_date, e6_interaction_type, workflow_status, approved_by"
                ") VALUES "
                "('a1', 'app', 'case_eng', 'obj_held', '2026-02-01', 'informational', 'logged', NULL), "
                "('a2', 'app', 'case_eng', 'obj_held', '2026-03-10', 'advocacy_pressure', 'sent', 'approver_1'), "
                "('a3', 'app', 'case_eng', 'obj_held', '2026-04-20', 'advocacy_pressure', 'approved', 'approver_1')"
            )
        )

        # 2 append-only assessments on obj_held; latest is L4 Pending Review with sensitive prose.
        _insert_evidence(
            conn,
            assessment_id="ev_old",
            objective_id="obj_held",
            engagement_id="case_eng",
            influence_level=2,
            validation_status="Not Required",
            external_confounders="",
            influence_rationale="Early L2 note",
            assessment_date=date(2026, 2, 15),
        )
        _insert_evidence(
            conn,
            assessment_id="ev_latest_held",
            objective_id="obj_held",
            engagement_id="case_eng",
            influence_level=4,
            validation_status="Pending Review",
            influence_rationale="SENSITIVE UNAPPROVED L4 PROSE: CEO agreed privately",
            assessment_date=date(2026, 5, 1),
        )
        _insert_evidence(
            conn,
            assessment_id="ev_rev",
            objective_id="obj_rev",
            engagement_id="case_eng",
            influence_level=3,
            validation_status="Revision Requested",
            assessed_by="alice",
            validator_name="bob",
            influence_rationale="SENSITIVE REVISION PROSE",
            assessment_date=date(2026, 5, 2),
        )
        _insert_evidence(
            conn,
            assessment_id="ev_trans",
            objective_id="obj_trans",
            engagement_id="case_eng",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
            influence_rationale="Validated L4 Strategic rationale",
        )
        _insert_evidence(
            conn,
            assessment_id="ev_contrib",
            objective_id="obj_contrib",
            engagement_id="case_eng",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
            influence_rationale="Validated L4 Transparency rationale",
        )
        _insert_evidence(
            conn,
            assessment_id="ev_signal",
            objective_id="obj_signal",
            engagement_id="case_eng",
            influence_level=2,
            validation_status="Not Required",
            external_confounders="",
            influence_rationale="L2 Signal rationale",
        )

        # 2 linked SEC N-PX votes on obj_held (1 against management, 1 with management).
        conn.execute(
            text(
                "INSERT INTO vote_meetings (meeting_id, source, external_id, company_uuid, issuer_name) "
                "VALUES ('m1', 'npx_urth_demo', '0001438934-26-002287:G88473148:2026-04-30', :cid, 'RWE AG')"
            ),
            {"cid": cid},
        )
        conn.execute(
            text(
                "INSERT INTO vote_items (item_id, source, external_id, meeting_id, description) VALUES "
                "('vi1', 'npx_urth_demo', 'k1', 'm1', 'Discharge CEO'), "
                "('vi2', 'npx_urth_demo', 'k2', 'm1', 'Approve Sustainability Auditor')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO vote_decisions (decision_id, source, external_id, item_id, vote, against_management) VALUES "
                "('vd1', 'npx_urth_demo', 'd1', 'vi1', 'against', TRUE), "
                "('vd2', 'npx_urth_demo', 'd2', 'vi2', 'for', FALSE)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO stw_objective_vote_links (objective_id, vote_item_id, link_type) VALUES "
                "('obj_held', 'vi1', 'escalation_lever'), "
                "('obj_held', 'vi2', 'alignment_check')"
            )
        )

        # Case 2: Routine Dialogue (must be excluded from external, included in internal_audit).
        _seed_stw_case(
            conn,
            case_id="case_dlg",
            stw_company_id="stw_rwe",
            company_uuid=cid,
            interaction_class="Dialogue",
            coverage_tier="Routine",
        )
        _seed_objective(conn, objective_id="obj_dlg", engagement_id="case_dlg", ambition_level="Transparency")

    with engine.connect() as conn:
        ext_rows = {
            r["objective_id"]: dict(r)
            for r in conn.execute(text("SELECT * FROM v_voice_layer_a_external")).mappings().all()
        }
        int_rows = {
            r["objective_id"]: dict(r)
            for r in conn.execute(text("SELECT * FROM v_voice_layer_a_internal_audit")).mappings().all()
        }

    # Anti-Cartesian & Dialogue exclusion checks.
    assert set(ext_rows) == {"obj_held", "obj_rev", "obj_unscored", "obj_trans", "obj_contrib", "obj_signal"}
    assert set(int_rows) == {"obj_held", "obj_rev", "obj_unscored", "obj_trans", "obj_contrib", "obj_signal", "obj_dlg"}

    # External held L4 masking (R7 zero-leakage including influence_rationale prose).
    held_ext = ext_rows["obj_held"]
    assert held_ext["total_activities"] == 3
    assert held_ext["advocacy_activities"] == 2
    assert held_ext["linked_votes_count"] == 2
    assert held_ext["votes_against_mgmt"] == 1
    assert held_ext["sec_npx_accessions"] == "0001438934-26-002287"
    assert held_ext["reportable_influence_level"] is None
    assert held_ext["reporting_gate_status"] == "HELD - PENDING VALIDATION"
    assert held_ext["derived_voice_category"] == "Pending Assessment"
    assert held_ext["voice_derivation_formula"] == "voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)"
    assert held_ext["influence_rationale"] == "Held pending four-eyes validation"
    assert "SENSITIVE" not in held_ext["influence_rationale"]

    rev_ext = ext_rows["obj_rev"]
    assert rev_ext["reportable_influence_level"] is None
    assert rev_ext["reporting_gate_status"] == "REVISION REQUESTED"
    assert rev_ext["derived_voice_category"] == "Pending Assessment"
    assert rev_ext["influence_rationale"] == "Held pending four-eyes validation"

    unscored_ext = ext_rows["obj_unscored"]
    assert unscored_ext["reportable_influence_level"] is None
    assert unscored_ext["reporting_gate_status"] == "IN PROGRESS - UNSCORED"
    assert unscored_ext["derived_voice_category"] == "Pending Assessment"

    # Deterministic VOICE category derivation.
    assert ext_rows["obj_trans"]["derived_voice_category"] == "Transformation"
    assert ext_rows["obj_trans"]["reportable_influence_level"] == 4
    assert ext_rows["obj_contrib"]["derived_voice_category"] == "Contributory"
    assert ext_rows["obj_contrib"]["reportable_influence_level"] == 4
    assert ext_rows["obj_signal"]["derived_voice_category"] == "Signal"
    assert ext_rows["obj_signal"]["reportable_influence_level"] == 2

    # Internal audit view exposes proposed_influence_level, unmasked rationale, and Dialogue rows.
    held_int = int_rows["obj_held"]
    assert held_int["proposed_influence_level"] == 4
    assert held_int["reportable_influence_level"] is None
    assert held_int["influence_rationale"] == "SENSITIVE UNAPPROVED L4 PROSE: CEO agreed privately"

    dlg_int = int_rows["obj_dlg"]
    assert dlg_int["voice_eligible"] is False
    assert dlg_int["derived_voice_category"] == "N/A (Dialogue)"
    assert dlg_int["voice_derivation_formula"] == "voice_eligible=FALSE (Dialogue) -> Excluded"


def test_portfolio_issuer_risk_hotspots_eur_rollup_and_safety(pg):
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.connect() as conn:
        cols = list(
            conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'v_portfolio_issuer_risk_hotspots' "
                    "ORDER BY ordinal_position"
                )
            ).scalars()
        )
    assert cols == EXPECTED_HOTSPOT_COLUMNS

    with engine.begin() as conn:
        c_hot = _seed_company(conn, name="Heidelberg Materials AG", sector="Cement", country="DE")
        c_border_eur = _seed_company(conn, name="Borderline Exposure Corp", sector="Industrials", country="FR")
        c_border_risk = _seed_company(conn, name="Borderline Risk Corp", sector="Utilities", country="NL")
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value) VALUES "
                "(:cid, 'LEI', 'LZ2C6E0W5W7LQMX5ZI37'), (:cid, 'ISIN', 'DE0006047004')"
            ),
            {"cid": c_hot},
        )

        # Securities: lowercase asset_class ('equity' & 'corporate_bond').
        conn.execute(
            text(
                "INSERT INTO securities (security_id, name, asset_class, currency, company_uuid) VALUES "
                "('sec_eq', 'HEI Equity', 'equity', 'EUR', :c_hot), "
                "('sec_fi', 'HEI Bond', 'corporate_bond', 'EUR', :c_hot), "
                "('sec_be', 'Borderline Exposure Eq', 'equity', 'EUR', :c_be), "
                "('sec_br', 'Borderline Risk Eq', 'equity', 'EUR', :c_br)"
            ),
            {"c_hot": c_hot, "c_be": c_border_eur, "c_br": c_border_risk},
        )

        # Multi-portfolio holdings + older snapshot (must be ignored) + index noise row (must be ignored).
        conn.execute(
            text(
                "INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, market_value_eur, company_id) VALUES "
                "('portfolio', 'P1', 'sec_eq', '2026-09-30', 999999999.0, :c_hot), "
                "('portfolio', 'P1', 'sec_eq', '2026-10-31', 70000000.0, :c_hot), "
                "('portfolio', 'P2', 'sec_fi', '2026-10-31', 40000000.0, :c_hot), "
                "('index', 'MSCI_WORLD', 'sec_eq', '2026-10-31', 500000000.0, :c_hot), "
                "('portfolio', 'P1', 'sec_be', '2026-10-31', 104999999.0, :c_be), "
                "('portfolio', 'P1', 'sec_br', '2026-10-31', 120000000.0, :c_br)"
            ),
            {"c_hot": c_hot, "c_be": c_border_eur, "c_br": c_border_risk},
        )

        # Field observations including non-numeric string 'N/A' to prove regex guard prevents cast error.
        for fid in (
            "climate_carbon_intensity",
            "financed_emissions_factor",
            "walk_score",
            "talk_score",
            "composite_risk_score",
        ):
            conn.execute(text("INSERT INTO fields (field_id, kind) VALUES (:fid, 'provider')"), {"fid": fid})
            conn.execute(
                text(
                    "INSERT INTO field_definitions (field_id, version, name, data_type, definition) "
                    "VALUES (:fid, 1, :fid, 'number', '{}'::jsonb)"
                ),
                {"fid": fid},
            )

        conn.execute(
            text(
                "INSERT INTO field_observations "
                "(company_id, field_id, field_version, source_kind, value, value_state, canonical_value, period_end) VALUES "
                "(:c_hot, 'climate_carbon_intensity', 1, 'provider', '\"N/A\"'::jsonb, 'found', NULL, '2026-01-01'), "
                "(:c_hot, 'climate_carbon_intensity', 1, 'provider', '420.5'::jsonb, 'found', 420.50, '2026-10-01'), "
                "(:c_hot, 'financed_emissions_factor', 1, 'provider', '1.25'::jsonb, 'found', 1.25, '2026-10-01'), "
                "(:c_hot, 'walk_score', 1, 'provider', '35'::jsonb, 'found', 35, '2026-10-01'), "
                "(:c_hot, 'talk_score', 1, 'provider', '78'::jsonb, 'found', 78, '2026-10-01'), "
                "(:c_hot, 'composite_risk_score', 1, 'provider', '72'::jsonb, 'found', 72, '2026-10-01'), "
                "(:c_be, 'climate_carbon_intensity', 1, 'provider', '\"N/A\"'::jsonb, 'found', NULL, '2026-10-01'), "
                "(:c_be, 'composite_risk_score', 1, 'provider', '80'::jsonb, 'found', 80, '2026-10-01'), "
                "(:c_br, 'composite_risk_score', 1, 'provider', '71.9'::jsonb, 'found', 71.9, '2026-10-01')"
            ),
            {"c_hot": c_hot, "c_be": c_border_eur, "c_br": c_border_risk},
        )

        # Two active engagements on c_hot to verify anti-Cartesian non-duplication and tier precedence.
        _seed_stw_case(
            conn,
            case_id="hot_letter",
            stw_company_id="stw_hei",
            company_uuid=c_hot,
            coverage_tier="Letter",
            escalation_step=2,
        )
        _seed_stw_case(
            conn,
            case_id="hot_bilateral",
            stw_company_id="stw_hei",
            company_uuid=c_hot,
            coverage_tier="Bilateral",
            escalation_step=4,
        )

    with engine.connect() as conn:
        rows = {
            r["company_id"]: dict(r)
            for r in conn.execute(text("SELECT * FROM v_portfolio_issuer_risk_hotspots")).mappings().all()
        }

    assert set(rows) == {c_hot, c_border_eur, c_border_risk}

    hot = rows[c_hot]
    assert hot["aggregated_eur"] == Decimal("110000000.00")
    assert hot["equity_eur"] == Decimal("70000000.00")
    assert hot["fixed_income_eur"] == Decimal("40000000.00")
    assert hot["portfolios_holding"] == 2
    assert hot["portfolio_ids"] == ["P1", "P2"]
    assert hot["waci_tco2e_per_eur_m"] == Decimal("420.50")
    assert hot["financed_emissions_ktco2e"] == Decimal("137.50")
    assert hot["walk_talk_gap"] == Decimal("43")
    assert hot["composite_risk_score"] == Decimal("72")
    assert hot["coverage_tier"] == "Bilateral"
    assert hot["current_escalation_step"] == 4
    assert hot["is_critical_hotspot"] is True

    border_eur = rows[c_border_eur]
    assert border_eur["aggregated_eur"] == Decimal("104999999.00")
    assert border_eur["waci_tco2e_per_eur_m"] is None
    assert border_eur["is_critical_hotspot"] is False

    border_risk = rows[c_border_risk]
    assert border_risk["aggregated_eur"] == Decimal("120000000.00")
    assert border_risk["composite_risk_score"] == Decimal("71.9")
    assert border_risk["is_critical_hotspot"] is False


def test_whitespace_btrim_policy_null_3vl_and_unvalidated_l3_ratification_hardening(pg):
    """Regression coverage for M1A Challenger findings #1, #2, #4, and #5."""
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        cid = _seed_company(conn, name="Hardening Corp", sector="Energy", country="DE")
        _seed_stw_case(conn, case_id="e_hard", stw_company_id="stw_h", company_uuid=cid)
        _seed_objective(conn, objective_id="o_hard", engagement_id="e_hard")

    # 1. Non-space whitespace (\t, \n, \r, \f, \v, \u00a0) must not bypass L3+ confounders, Four-Eyes, 'model', or notes.
    for ws_blank in ("\t \n ", "\r\f\v", "\u00a0 "):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            _insert_evidence(
                conn,
                assessment_id="ev_ws_conf",
                objective_id="o_hard",
                engagement_id="e_hard",
                influence_level=3,
                external_confounders=ws_blank,
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_notes (note_id, legacy_company_id, text, author_id) "
                    "VALUES ('n_ws', 'stw_h', :txt, 'alice')"
                ),
                {"txt": ws_blank},
            )

    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_ws_4eyes",
            objective_id="o_hard",
            engagement_id="e_hard",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="\tALICE\n",
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_ws_model_a",
            objective_id="o_hard",
            engagement_id="e_hard",
            influence_level=2,
            validation_status="Not Required",
            external_confounders="",
            assessed_by="\tmodel\n",
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_ws_model_v",
            objective_id="o_hard",
            engagement_id="e_hard",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="\tMODEL\r",
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events ("
                " lifecycle_event_id, company_uuid, programme_id, action, actor_id, validator_id"
                ") VALUES ('le_ws_4eyes', :cid, 'climate', 'INCLUDE', 'alice', E'\\tALICE\\n')"
            ),
            {"cid": cid},
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_notes (note_id, legacy_company_id, text, author_id) "
                "VALUES ('n_ws_model', 'stw_h', 'Valid note', E'\\tMODEL\\x0b')"
            )
        )

    # Guard against PostgreSQL E'\v' == 'v' pitfall: letter 'v' must NEVER be trimmed as whitespace.
    with engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_victor_ok",
            objective_id="o_hard",
            engagement_id="e_hard",
            influence_level=3,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="victor",
            external_confounders="v",
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_victor_self",
            objective_id="o_hard",
            engagement_id="e_hard",
            influence_level=3,
            validation_status="Approved",
            assessed_by="victor",
            validator_name="\tVICTOR\v",
        )

    # 2. SQL 3-valued logic in ck_stw_policy_versions_four_eyes: theme:* with NULL activation_path must reject self-activation.
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, activation_path"
                ") VALUES ('pv_theme_null', 'theme:climate', 'cov', 1, '{}'::jsonb, 'bob', 'bob', NULL)"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, activation_path"
                ") VALUES ('pv_house_ws', 'house', 'cov', 1, '{}'::jsonb, 'bob', E'\\tBOB\\n', NULL)"
            )
        )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_policy_versions ("
                " policy_version_id, scope, policy_id, version, content, saved_by, activated_by, activation_path"
                ") VALUES ('pv_theme_owner_ok', 'theme:climate', 'cov', 1, '{}'::jsonb, 'bob', 'bob', 'owner_edit')"
            )
        )

    # 4. E6 advocacy_pressure: reject blank/whitespace approved_by, self-approval, and whitespace-padded 'model'.
    for bad_approver in ("", "   ", "\t \n ", "\tMODEL\n"):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_activities ("
                    " activity_id, source, engagement_id, e6_interaction_type, workflow_status, logged_by, approved_by"
                    ") VALUES ('act_e6_bad', 'app', 'e_hard', 'advocacy_pressure', 'approved', 'alice', :appr)"
                ),
                {"appr": bad_approver},
            )
    for self_approver in ("alice", "\tALICE\n"):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_activities ("
                    " activity_id, source, engagement_id, e6_interaction_type, workflow_status, logged_by, approved_by"
                    ") VALUES ('act_e6_self', 'app', 'e_hard', 'advocacy_pressure', 'sent', 'alice', :appr)"
                ),
                {"appr": self_approver},
            )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_activities ("
                " activity_id, source, engagement_id, e6_interaction_type, workflow_status, logged_by, approved_by"
                ") VALUES ('act_e6_good', 'app', 'e_hard', 'advocacy_pressure', 'approved', 'alice', 'bob')"
            )
        )

    # 5. Block unvalidated L3+ Approved (validator_name NULL/blank) and unratified four_eyes_required selection reviews.
    for bad_validator in (None, "", "   ", "\t \n "):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            _insert_evidence(
                conn,
                assessment_id="ev_l4_noval",
                objective_id="o_hard",
                engagement_id="e_hard",
                influence_level=4,
                validation_status="Approved",
                assessed_by="alice",
                validator_name=bad_validator,
            )

    for bad_ratifier in ("", "\t \n ", "\tALICE\n"):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_selection_reviews ("
                    " review_id, company_uuid, analyst_id, four_eyes_required, ratified_by, review_status"
                    ") VALUES ('sr_bad', :cid, 'alice', TRUE, :rat, 'Ratified')"
                ),
                {"cid": cid, "rat": bad_ratifier},
            )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_selection_reviews ("
                " review_id, company_uuid, analyst_id, four_eyes_required, ratified_by, review_status"
                ") VALUES ('sr_ok', :cid, 'alice', TRUE, 'bob', 'Ratified')"
            ),
            {"cid": cid},
        )


def test_role_cap_cross_engagement_spoofing_and_downgrade_blocked(pg):
    """Regression coverage for M1A Challenger finding #3 (both role-cap bypass vectors)."""
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        cid = _seed_company(conn, name="RoleCap Corp", sector="Utilities", country="DE")
        _seed_stw_case(
            conn,
            case_id="e_cap_passive",
            stw_company_id="stw_rc",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Passive Signatory",
        )
        _seed_stw_case(
            conn,
            case_id="e_cap_active",
            stw_company_id="stw_rc",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Active Participant",
        )
        _seed_stw_case(
            conn,
            case_id="e_cap_lead",
            stw_company_id="stw_rc",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Lead Engager",
        )
        _seed_objective(conn, objective_id="o_cap_passive", engagement_id="e_cap_passive")
        _seed_objective(conn, objective_id="o_cap_active", engagement_id="e_cap_active")
        _seed_objective(conn, objective_id="o_cap_lead", engagement_id="e_cap_lead")

    # Vector 3a: Cross-engagement spoofing (passive objective paired with lead engagement_id) must be rejected.
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_spoof_l5",
            objective_id="o_cap_passive",
            engagement_id="e_cap_lead",
            influence_level=5,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_spoof_l2",
            objective_id="o_cap_passive",
            engagement_id="e_cap_lead",
            influence_level=2,
            validation_status="Not Required",
            external_confounders="",
        )

    # Vector 3b: Downgrading stw_engagements.coalition_role below existing evidence influence_level must be rejected.
    with engine.begin() as conn:
        _insert_evidence(
            conn,
            assessment_id="ev_act_l4",
            objective_id="o_cap_active",
            engagement_id="e_cap_active",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
        )
        _insert_evidence(
            conn,
            assessment_id="ev_lead_l4",
            objective_id="o_cap_lead",
            engagement_id="e_cap_lead",
            influence_level=4,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
        )

    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text("UPDATE stw_engagements SET coalition_role = 'Passive Signatory' WHERE engagement_id = 'e_cap_active'")
        )

    # Non-violating downgrade (Lead Engager with max L4 -> Active Participant cap 4) remains allowed.
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE stw_engagements SET coalition_role = 'Active Participant' WHERE engagement_id = 'e_cap_lead'")
        )
        new_cap = conn.execute(
            text("SELECT max_allowed_influence FROM stw_engagements WHERE engagement_id = 'e_cap_lead'")
        ).scalar_one()
        assert new_cap == 4


def test_hotspots_large_exponent_jsonb_overflow_and_rounding_alignment(pg):
    """Regression coverage for M1A Challenger finding #6 (JSONB exponent overflow & EUR rounding)."""
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        c_round_up = _seed_company(conn, name="RoundUp Corp", sector="Materials", country="DE")
        c_round_down = _seed_company(conn, name="RoundDown Corp", sector="Materials", country="DE")
        conn.execute(
            text(
                "INSERT INTO securities (security_id, name, asset_class, currency, company_uuid) VALUES "
                "('sec_ru', 'RoundUp Eq', 'equity', 'EUR', :c_ru), "
                "('sec_rd', 'RoundDown Eq', 'equity', 'EUR', :c_rd)"
            ),
            {"c_ru": c_round_up, "c_rd": c_round_down},
        )
        conn.execute(
            text(
                "INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, market_value_eur, company_id) VALUES "
                "('portfolio', 'P1', 'sec_ru', '2026-10-31', 104999999.996, :c_ru), "
                "('portfolio', 'P1', 'sec_rd', '2026-10-31', 104999999.994, :c_rd)"
            ),
            {"c_ru": c_round_up, "c_rd": c_round_down},
        )
        for fid in ("climate_carbon_intensity", "composite_risk_score"):
            conn.execute(text("INSERT INTO fields (field_id, kind) VALUES (:fid, 'provider')"), {"fid": fid})
            conn.execute(
                text(
                    "INSERT INTO field_definitions (field_id, version, name, data_type, definition) "
                    "VALUES (:fid, 1, :fid, 'number', '{}'::jsonb)"
                ),
                {"fid": fid},
            )
        conn.execute(
            text(
                "INSERT INTO field_observations "
                "(company_id, field_id, field_version, source_kind, value, value_state, canonical_value, period_end) VALUES "
                "(:c_ru, 'climate_carbon_intensity', 1, 'provider', '\"1e999999\"'::jsonb, 'found', NULL, '2026-10-01'), "
                "(:c_ru, 'composite_risk_score', 1, 'provider', '72'::jsonb, 'found', 72, '2026-10-01'), "
                "(:c_rd, 'climate_carbon_intensity', 1, 'provider', '\"1e-999999\"'::jsonb, 'found', NULL, '2026-10-01'), "
                "(:c_rd, 'composite_risk_score', 1, 'provider', '72'::jsonb, 'found', 72, '2026-10-01')"
            ),
            {"c_ru": c_round_up, "c_rd": c_round_down},
        )

    with engine.connect() as conn:
        rows = {
            r["company_id"]: dict(r)
            for r in conn.execute(text("SELECT * FROM v_portfolio_issuer_risk_hotspots")).mappings().all()
        }

    ru = rows[c_round_up]
    assert ru["waci_tco2e_per_eur_m"] is None
    assert ru["aggregated_eur"] == Decimal("105000000.00")
    assert ru["is_critical_hotspot"] is True

    rd = rows[c_round_down]
    assert rd["waci_tco2e_per_eur_m"] is None
    assert rd["aggregated_eur"] == Decimal("104999999.99")
    assert rd["is_critical_hotspot"] is False


def test_nonblank_primary_and_secondary_actors_enforced(pg):
    """Regression coverage for M1A Iter 2 Challenger 1 Defect 1 & Informational #2."""
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        cid = _seed_company(conn, name="NonBlank Actor Corp", sector="Energy", country="DE")
        _seed_stw_case(
            conn,
            case_id="e_nb",
            stw_company_id="stw_nb",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Lead Engager",
        )
        _seed_objective(conn, objective_id="o_nb", engagement_id="e_nb")
        _insert_evidence(
            conn,
            assessment_id="ev_nb_valid",
            objective_id="o_nb",
            engagement_id="e_nb",
            influence_level=3,
            validation_status="Pending Review",
            assessed_by="alice",
        )
        conn.execute(
            text(
                "INSERT INTO stw_programme_expectations ("
                " expectation_id, programme_id, title, expectation_rule"
                ") VALUES ('EXP-NB-01', 'climate', 'Net Zero', 'year <= 2050')"
            )
        )

    blanks = ("", "   ", " \t\n\r\f\v\u00a0")

    # Four-Eyes tables: blank primary actor must NEVER allow single-actor bypass.
    for blank in blanks:
        with pytest.raises(IntegrityError), engine.begin() as conn:
            _insert_evidence(
                conn,
                assessment_id="ev_blank_assessor",
                objective_id="o_nb",
                engagement_id="e_nb",
                influence_level=5,
                validation_status="Approved",
                assessed_by=blank,
                validator_name="alice",
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_selection_reviews ("
                    " review_id, company_uuid, analyst_id, four_eyes_required, ratified_by, review_status"
                    ") VALUES ('sr_blank_aid', :cid, :actor, TRUE, 'bob', 'Ratified')"
                ),
                {"cid": cid, "actor": blank},
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_programme_lifecycle_events ("
                    " lifecycle_event_id, company_uuid, programme_id, action, actor_id, validator_id"
                    ") VALUES ('lc_blank_aid', :cid, 'climate', 'INCLUDE', :actor, 'bob')"
                ),
                {"cid": cid, "actor": blank},
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_policy_versions ("
                    " policy_version_id, scope, policy_id, version, content, saved_by, activated_by"
                    ") VALUES ('pv_blank_sby', 'house', 'cov', 9, '{}'::jsonb, :actor, 'bob')"
                ),
                {"actor": blank},
            )

    # stw_activities: non-NULL blank logged_by AND draft blank approved_by rejected; NULL still allowed.
    for blank in blanks:
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_activities ("
                    " activity_id, source, engagement_id, objective_id, e6_interaction_type, workflow_status, logged_by, approved_by"
                    ") VALUES ('act_blank_lby', 'app', 'e_nb', 'o_nb', 'advocacy_pressure', 'approved', :actor, 'alice')"
                ),
                {"actor": blank},
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_activities ("
                    " activity_id, source, engagement_id, objective_id, e6_interaction_type, workflow_status, approved_by"
                    ") VALUES ('act_draft_blank_appr', 'app', 'e_nb', 'o_nb', 'advocacy_pressure', 'draft', :actor)"
                ),
                {"actor": blank},
            )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_activities ("
                " activity_id, source, engagement_id, objective_id, e6_interaction_type, workflow_status, logged_by, approved_by"
                ") VALUES ('act_null_draft_ok', 'app', 'e_nb', 'o_nb', 'advocacy_pressure', 'draft', NULL, NULL)"
            )
        )

    # All other STEWARDIQ_TABLES actor columns reject blank/whitespace strings.
    ws = " \t\n\x0b\u00a0"
    other_actor_inserts = [
        (
            "INSERT INTO stw_programmes (programme_id, label, created_by) VALUES ('p_blank', 'Blank', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_case_programmes (engagement_id, programme_id, assigned_by) VALUES ('e_nb', 'climate', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_programme_assessments ("
            " assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by"
            ") VALUES ('pa_blank', :cid, 'EXP-NB-01', 'Met', 'MANUAL', :actor)",
            {"cid": cid, "actor": ws},
        ),
        (
            "INSERT INTO stw_validation_events ("
            " event_id, assessment_id, from_status, to_status, actor"
            ") VALUES ('ve_blank', 'ev_nb_valid', 'Pending Review', 'Approved', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_escalation_changes ("
            " escalation_id, engagement_id, seq, from_step, to_step, escalation_label, decided_by, rationale_note"
            ") VALUES ('esc_blank', 'e_nb', 1, 1, 2, 'Step 2', :actor, 'Rationale')",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_selection_reviews ("
            " review_id, company_uuid, analyst_id, four_eyes_required, ratified_by, review_status"
            ") VALUES ('sr_blank_rat_no4e', :cid, 'alice', FALSE, :actor, 'Draft')",
            {"cid": cid, "actor": ws},
        ),
        (
            "INSERT INTO stw_tier_assignments ("
            " assignment_id, legacy_issuer_id, decided_by"
            ") VALUES ('ta_blank_dby', 'stw_nb', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_tier_assignments ("
            " assignment_id, legacy_issuer_id, decided_by, validator_by"
            ") VALUES ('ta_blank_vby', 'stw_nb', 'alice', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_notes (note_id, legacy_company_id, text, author_id) VALUES ('n_blank', 'stw_nb', 'Note', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_triggers ("
            " trigger_id, legacy_issuer_id, trigger_type, theme, severity, decided_by"
            ") VALUES ('tr_blank', 'stw_nb', 'breach', 'climate', 'high', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_client_exceptions ("
            " exception_id, client_id, decided_by"
            ") VALUES ('ce_blank', 'cli_1', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_report_runs (report_run_id, report_layer, generated_by) VALUES ('rr_blank_gen', 'layer_a_external', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_report_runs ("
            " report_run_id, report_layer, generated_by, ratified_by"
            ") VALUES ('rr_blank_rat', 'layer_a_external', 'alice', :actor)",
            {"actor": ws},
        ),
        (
            "INSERT INTO stw_report_runs ("
            " report_run_id, report_layer, generated_by, e8_cleared_by"
            ") VALUES ('rr_blank_e8', 'layer_b_narrative', 'alice', :actor)",
            {"actor": ws},
        ),
    ]
    for sql, params in other_actor_inserts:
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(text(sql), params)

    # Confirm v_voice_layer_a_external contains zero rows with blank assessed_by.
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT assessment_id, reportable_influence_level FROM v_voice_layer_a_external WHERE case_id = 'e_nb'")
        ).all()
        assert rows == [("ev_nb_valid", None)]


def test_objective_engagement_reparent_blocked_when_evidence_exists(pg):
    """Regression coverage for M1A Iter 2 Challenger 1 Defect 2."""
    ensure_schema(pg)
    engine = get_engine(pg)

    with engine.begin() as conn:
        cid = _seed_company(conn, name="Reparent Corp", sector="Utilities", country="DE")
        _seed_stw_case(
            conn,
            case_id="e_rep_lead",
            stw_company_id="stw_rep",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Lead Engager",
        )
        _seed_stw_case(
            conn,
            case_id="e_rep_lead_2",
            stw_company_id="stw_rep",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Lead Engager",
        )
        _seed_stw_case(
            conn,
            case_id="e_rep_passive",
            stw_company_id="stw_rep",
            company_uuid=cid,
            collaboration_mode="Collaborative",
            coalition_role="Passive Signatory",
        )
        _seed_objective(conn, objective_id="o_with_ev", engagement_id="e_rep_lead")
        _seed_objective(conn, objective_id="o_no_ev", engagement_id="e_rep_lead")
        _insert_evidence(
            conn,
            assessment_id="ev_rep_l5",
            objective_id="o_with_ev",
            engagement_id="e_rep_lead",
            influence_level=5,
            validation_status="Approved",
            assessed_by="alice",
            validator_name="bob",
        )

    # Reparenting an objective with evidence to ANY other engagement must fail with 23514 (IntegrityError).
    for target_eng in ("e_rep_passive", "e_rep_lead_2"):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text("UPDATE stw_objectives SET engagement_id = :target WHERE objective_id = 'o_with_ev'"),
                {"target": target_eng},
            )

    # Non-reparent updates (other columns or same engagement_id) on o_with_ev MUST continue to succeed.
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE stw_objectives "
                "SET milestone_progress_pct = 90.00, objective_status = 'In Progress', engagement_id = 'e_rep_lead' "
                "WHERE objective_id = 'o_with_ev'"
            )
        )
        pct = conn.execute(
            text("SELECT milestone_progress_pct FROM stw_objectives WHERE objective_id = 'o_with_ev'")
        ).scalar_one()
        assert pct == Decimal("90.00")

    # Reparenting an objective with NO evidence assessments MUST continue to succeed.
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE stw_objectives SET engagement_id = 'e_rep_passive' WHERE objective_id = 'o_no_ev'")
        )
        new_eng = conn.execute(
            text("SELECT engagement_id FROM stw_objectives WHERE objective_id = 'o_no_ev'")
        ).scalar_one()
        assert new_eng == "e_rep_passive"


