"""Explicit idempotent StewardIQ M1A schema steps, programme seeds, trigger & SQL views.

Wired into ``SCHEMA_STEPS`` in ``arp.storage.postgres_schema`` so both fresh
databases (created by ``Base.metadata.create_all``) and upgraded existing
databases (where ``_add_missing_columns`` adds plain nullable columns) converge
to identical generated columns, foreign keys, CHECK constraints, role-cap
trigger, built-in programme seeds, and deterministic SQL views with zero drift.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy import Connection

# PostgreSQL E'...' treats \v as literal 'v'; use \x0b for vertical tab (plus NBSP \u00a0).
_WS_CHARS = r"E' \t\n\r\f\x0b\u00a0'"


def _btrim(col: str) -> str:
    return f"btrim({col}, {_WS_CHARS})"


BUILTIN_PROGRAMMES: tuple[tuple[str, str, str, str], ...] = (
    (
        "climate",
        "Climate",
        "Climate transition, decarbonisation & Paris alignment engagement programme",
        "climate_mitigation",
    ),
    (
        "nature",
        "Nature",
        "Natural capital, biodiversity & land use engagement programme",
        "natural_capital",
    ),
    (
        "governance",
        "Governance",
        "Corporate governance, board effectiveness & executive remuneration engagement programme",
        "governance_board_pay",
    ),
    (
        "ai",
        "AI",
        "Responsible AI, digital ethics & data governance engagement programme",
        "digital_responsibility",
    ),
    (
        "supply_chain",
        "Supply Chain",
        "Supply chain human rights, labour standards & value-chain due diligence engagement programme",
        "human_rights",
    ),
    (
        "norm_violations",
        "Norm Violations",
        "UNGC / OECD Guidelines norm violations & severe controversy remediation engagement programme",
        "business_ethics",
    ),
)

_NOT_NULL_BACKFILLS: tuple[tuple[str, str, str], ...] = (
    ("stw_engagements", "interaction_class", "'Engagement'"),
    ("stw_engagements", "collaboration_mode", "'Individual'"),
    ("stw_engagements", "coalition_role", "'N/A (Individual)'"),
    ("stw_engagements", "current_escalation_step", "1"),
    ("stw_engagements", "schema_version", "'1.0'"),
    ("stw_engagements", "extension_metadata", "'{}'::jsonb"),
    ("stw_objectives", "description", "''"),
    ("stw_objectives", "house_expectation", "''"),
    ("stw_objectives", "milestone_progress_pct", "0.00"),
    ("stw_objectives", "extension_metadata", "'{}'::jsonb"),
    ("stw_activities", "e6_interaction_type", "'informational'"),
    ("stw_activities", "workflow_status", "'draft'"),
    ("stw_activities", "citation_ids", "'{}'::text[]"),
    ("stw_activities", "provenance", "'{}'::jsonb"),
    ("stw_activities", "extension_metadata", "'{}'::jsonb"),
    ("stw_commitments", "extension_metadata", "'{}'::jsonb"),
    ("vote_meetings", "extension_metadata", "'{}'::jsonb"),
    ("vote_items", "extension_metadata", "'{}'::jsonb"),
    ("vote_decisions", "engagement_conflict_flag", "false"),
    ("vote_decisions", "override_flag", "false"),
    ("vote_decisions", "extension_metadata", "'{}'::jsonb"),
)

_OPTIONAL_DEFAULTS: tuple[tuple[str, str, str], ...] = (
    ("stw_engagements", "created_at", "now()"),
    ("stw_engagements", "updated_at", "now()"),
    ("stw_objectives", "created_at", "now()"),
    ("stw_activities", "created_at", "now()"),
)

_GENERATED_COLUMNS: tuple[tuple[str, str, str, str], ...] = (
    ("stw_engagements", "voice_eligible", "BOOLEAN", "interaction_class = 'Engagement'"),
    (
        "stw_engagements",
        "max_allowed_influence",
        "SMALLINT",
        "CASE WHEN coalition_role = 'Passive Signatory' THEN 2 "
        "WHEN coalition_role = 'Active Participant' THEN 4 ELSE 5 END",
    ),
    ("stw_evidence_assessments", "validation_required", "BOOLEAN", "influence_level >= 3"),
)

_EXTENDED_FKS: tuple[tuple[str, str, str, str, str | None], ...] = (
    ("stw_companies", "fk_stw_companies_company_uuid", "company_uuid", "companies (id)", None),
    ("stw_engagements", "fk_stw_engagements_company_uuid", "company_uuid", "companies (id)", None),
    ("stw_objectives", "fk_stw_objectives_programme_id", "programme_id", "stw_programmes (programme_id)", None),
    ("stw_objectives", "fk_stw_objectives_library_code", "library_code", "stw_objective_library (library_code)", None),
    ("stw_activities", "fk_stw_activities_document_id", "document_id", "documents (doc_id)", None),
    (
        "stw_commitments",
        "fk_stw_commitments_source_activity_id",
        "source_activity_id",
        "stw_activities (activity_id)",
        "SET NULL",
    ),
    ("stw_commitments", "fk_stw_commitments_verified_doc_id", "verified_doc_id", "documents (doc_id)", None),
    ("vote_meetings", "fk_vote_meetings_company_uuid", "company_uuid", "companies (id)", None),
    ("vote_items", "fk_vote_items_company_uuid", "company_uuid", "companies (id)", None),
    ("vote_decisions", "fk_vote_decisions_company_uuid", "company_uuid", "companies (id)", None),
)

_EXTENDED_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS ix_stw_companies_company_uuid ON stw_companies (company_uuid)",
    "CREATE INDEX IF NOT EXISTS ix_stw_engagements_company_uuid ON stw_engagements (company_uuid)",
    "CREATE INDEX IF NOT EXISTS ix_stw_engagements_voice_eligible ON stw_engagements (voice_eligible)",
    "CREATE INDEX IF NOT EXISTS ix_stw_objectives_programme_id ON stw_objectives (programme_id)",
    "CREATE INDEX IF NOT EXISTS ix_stw_objectives_library_code ON stw_objectives (library_code)",
    "CREATE INDEX IF NOT EXISTS ix_stw_activities_e6_status ON stw_activities (e6_interaction_type, workflow_status)",
    "CREATE INDEX IF NOT EXISTS ix_vote_meetings_company_uuid ON vote_meetings (company_uuid)",
    "CREATE INDEX IF NOT EXISTS ix_vote_items_company_uuid ON vote_items (company_uuid)",
    "CREATE INDEX IF NOT EXISTS ix_vote_decisions_source_accession ON vote_decisions (source_accession)",
)

_GOVERNANCE_CHECKS: tuple[tuple[str, str, str], ...] = (
    # stw_engagements
    ("stw_engagements", "ck_stw_engagements_interaction_class", "interaction_class IN ('Engagement', 'Dialogue')"),
    (
        "stw_engagements",
        "ck_stw_engagements_coverage_tier",
        "coverage_tier IS NULL OR coverage_tier IN ("
        "'bilateral', 'letter', 'monitor', 'collaborative', 'routine', "
        "'Bilateral', 'Collaborative', 'Letter', 'Monitor', 'Routine')",
    ),
    (
        "stw_engagements",
        "ck_stw_engagements_materiality_tier",
        "materiality_tier IS NULL OR materiality_tier IN ('Critical', 'High', 'Medium')",
    ),
    ("stw_engagements", "ck_stw_engagements_collaboration_mode", "collaboration_mode IN ('Individual', 'Collaborative')"),
    (
        "stw_engagements",
        "ck_stw_engagements_coalition_role",
        "coalition_role IN ('N/A (Individual)', 'Lead Engager', 'Co-Lead', 'Active Participant', 'Passive Signatory')",
    ),
    (
        "stw_engagements",
        "ck_stw_engagements_collab_role",
        "(collaboration_mode = 'Individual' AND coalition_role = 'N/A (Individual)') "
        "OR (collaboration_mode = 'Collaborative' AND coalition_role <> 'N/A (Individual)')",
    ),
    ("stw_engagements", "ck_stw_engagements_escalation_step", "current_escalation_step BETWEEN 1 AND 6"),
    # stw_objectives
    (
        "stw_objectives",
        "ck_stw_objectives_esg_pillar",
        "esg_pillar IS NULL OR esg_pillar IN ('Environmental', 'Social', 'Governance', 'Cross-Cutting / Strategy')",
    ),
    (
        "stw_objectives",
        "ck_stw_objectives_ambition_level",
        "ambition_level IS NULL OR ambition_level IN ('Transparency', 'Operational', 'Strategic')",
    ),
    (
        "stw_objectives",
        "ck_stw_objectives_objective_status",
        "objective_status IS NULL OR objective_status IN ("
        "'Not Started', 'Initiated', 'In Progress', 'On Track', 'Off Track', 'At Risk', "
        "'Milestone Reached', 'Milestone Achieved', "
        "'Achieved', 'Stalled', 'Closed - Achieved', 'Closed - Partially Achieved', 'Closed - Unachieved', 'Open')",
    ),
    (
        "stw_objectives",
        "ck_stw_objectives_status",
        "status IS NULL OR status IN ("
        "'open', 'closed', 'initiated', 'in_progress', 'achieved', 'stalled', 'abandoned', 'unachieved', "
        "'Not Started', 'Initiated', 'In Progress', 'On Track', 'Off Track', 'At Risk', "
        "'Milestone Reached', 'Milestone Achieved', "
        "'Achieved', 'Stalled', 'Closed - Achieved', 'Closed - Partially Achieved', 'Closed - Unachieved', 'Open')",
    ),
    ("stw_objectives", "ck_stw_objectives_milestone_pct", "milestone_progress_pct BETWEEN 0.00 AND 100.00"),
    # stw_activities (including E6 hard gate)
    (
        "stw_activities",
        "ck_stw_activities_channel",
        "channel IS NULL OR channel IN ("
        "'1-on-1 Meeting', 'Group / Coalition Meeting', 'Board Call', 'Formal Letter', "
        "'Email', 'AGM Question', 'PM Voice Capture', 'Other')",
    ),
    (
        "stw_activities",
        "ck_stw_activities_counterparty",
        "company_counterparty_level IS NULL OR company_counterparty_level IN ("
        "'Board / Chair', 'Lead Independent Director', 'C-Suite / Executive', "
        "'Operational Management', 'Sustainability / ESG Team', 'Investor Relations', 'Other')",
    ),
    (
        "stw_activities",
        "ck_stw_activities_receptiveness",
        "company_receptiveness IS NULL OR company_receptiveness IN ("
        "'High - Constructive', 'Medium - Neutral / Cautious', 'Low - Defensive / Resistant', 'No Response')",
    ),
    ("stw_activities", "ck_stw_activities_e6_type", "e6_interaction_type IN ('informational', 'advocacy_pressure', 'other')"),
    ("stw_activities", "ck_stw_activities_workflow_status", "workflow_status IN ('draft', 'approved', 'sent', 'logged')"),
    (
        "stw_activities",
        "ck_stw_activities_e6_advocacy_gate",
        "e6_interaction_type <> 'advocacy_pressure' OR workflow_status = 'draft' "
        f"OR (approved_by IS NOT NULL AND length({_btrim('approved_by')}) > 0)",
    ),
    (
        "stw_activities",
        "ck_stw_activities_e6_four_eyes",
        "e6_interaction_type <> 'advocacy_pressure' OR approved_by IS NULL OR logged_by IS NULL "
        f"OR lower({_btrim('approved_by')}) <> lower({_btrim('logged_by')})",
    ),
    (
        "stw_activities",
        "ck_stw_activities_no_model_approver",
        f"(approved_by IS NULL OR lower({_btrim('approved_by')}) <> 'model') "
        f"AND (logged_by IS NULL OR lower({_btrim('logged_by')}) <> 'model')",
    ),
    (
        "stw_activities",
        "ck_stw_activities_nonblank_actors",
        f"(logged_by IS NULL OR length({_btrim('logged_by')}) > 0) "
        f"AND (approved_by IS NULL OR length({_btrim('approved_by')}) > 0)",
    ),
    # stw_commitments (legacy + Watchdog statuses)
    (
        "stw_commitments",
        "ck_stw_commitments_status",
        "status IN ('open', 'verified', 'missed', 'Monitoring', 'Fulfilled', 'Partial', 'Broken', 'Withdrawn')",
    ),
    # stw_programmes & stw_case_programmes
    (
        "stw_programmes",
        "ck_stw_programmes_nonblank_actor",
        f"created_by IS NULL OR length({_btrim('created_by')}) > 0",
    ),
    (
        "stw_case_programmes",
        "ck_stw_case_programmes_nonblank_actor",
        f"assigned_by IS NULL OR length({_btrim('assigned_by')}) > 0",
    ),
    # stw_objective_library
    (
        "stw_objective_library",
        "ck_stw_obj_lib_esg_pillar",
        "esg_pillar IN ('Environmental', 'Social', 'Governance', 'Cross-Cutting / Strategy')",
    ),
    ("stw_objective_library", "ck_stw_obj_lib_ambition", "default_ambition IN ('Transparency', 'Operational', 'Strategic')"),
    # stw_programme_expectations
    (
        "stw_programme_expectations",
        "ck_stw_prog_exp_ambition",
        "ambition_level IN ('Transparency', 'Operational', 'Strategic')",
    ),
    # stw_programme_assessments
    (
        "stw_programme_assessments",
        "ck_stw_prog_assess_status",
        "status IN ('Met', 'Partial', 'Gap', 'Broken', 'No Data')",
    ),
    (
        "stw_programme_assessments",
        "ck_stw_prog_assess_source_kind",
        "source_kind IN ('EXTRACTION', 'XBRL', 'PROVIDER', 'MANUAL')",
    ),
    (
        "stw_programme_assessments",
        "ck_stw_prog_assess_no_model",
        f"lower({_btrim('assessed_by')}) <> 'model'",
    ),
    (
        "stw_programme_assessments",
        "ck_stw_prog_assess_nonblank_actor",
        f"length({_btrim('assessed_by')}) > 0",
    ),
    # stw_sector_material_risks
    (
        "stw_sector_material_risks",
        "ck_stw_sector_risk_pillar",
        "risk_pillar IN ('Transition', 'Physical / Nature', 'Supply Chain', 'Governance', 'AI / Cyber', 'Norms / Social')",
    ),
    ("stw_sector_material_risks", "ck_stw_sector_risk_materiality", "materiality_level IN ('Critical', 'High', 'Medium')"),
    # stw_evidence_assessments
    ("stw_evidence_assessments", "ck_stw_evidence_influence_level", "influence_level BETWEEN 1 AND 5"),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_validation_status",
        "validation_status IN ('Not Required', 'Pending Review', 'Approved', 'Revision Requested')",
    ),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_l3_validation_req",
        "influence_level < 3 OR validation_status <> 'Not Required'",
    ),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_l3_confounders",
        f"influence_level < 3 OR length({_btrim('external_confounders')}) > 0",
    ),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_l3_approved_validator",
        "influence_level < 3 OR validation_status <> 'Approved' "
        f"OR (validator_name IS NOT NULL AND length({_btrim('validator_name')}) > 0)",
    ),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_four_eyes",
        f"validator_name IS NULL OR (length({_btrim('validator_name')}) > 0 "
        f"AND lower({_btrim('validator_name')}) <> lower({_btrim('assessed_by')}))",
    ),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_no_model",
        f"lower({_btrim('assessed_by')}) <> 'model' "
        f"AND (validator_name IS NULL OR lower({_btrim('validator_name')}) <> 'model')",
    ),
    (
        "stw_evidence_assessments",
        "ck_stw_evidence_nonblank_actors",
        f"length({_btrim('assessed_by')}) > 0 "
        f"AND (validator_name IS NULL OR length({_btrim('validator_name')}) > 0)",
    ),
    # stw_validation_events
    ("stw_validation_events", "ck_stw_validation_events_no_model", f"lower({_btrim('actor')}) <> 'model'"),
    ("stw_validation_events", "ck_stw_validation_events_nonblank_actor", f"length({_btrim('actor')}) > 0"),
    # stw_escalation_changes
    ("stw_escalation_changes", "ck_stw_escalation_changes_from_step", "from_step BETWEEN 0 AND 6"),
    ("stw_escalation_changes", "ck_stw_escalation_changes_to_step", "to_step BETWEEN 1 AND 6"),
    ("stw_escalation_changes", "ck_stw_escalation_changes_no_model", f"lower({_btrim('decided_by')}) <> 'model'"),
    ("stw_escalation_changes", "ck_stw_escalation_changes_nonblank_actor", f"length({_btrim('decided_by')}) > 0"),
    # stw_objective_vote_links
    (
        "stw_objective_vote_links",
        "ck_stw_obj_vote_link_type",
        "link_type IN ('escalation_lever', 'alignment_check', 'conditional_warning', 'historical_context')",
    ),
    # stw_selection_reviews
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_company_ref",
        "company_uuid IS NOT NULL OR legacy_issuer_id IS NOT NULL",
    ),
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_review_type",
        "review_type IN ('initial_inclusion', 'periodic_continuation', 'ad_hoc_trigger', 'termination_review')",
    ),
    ("stw_selection_reviews", "ck_stw_selection_reviews_interaction", "interaction_class IN ('Engagement', 'Dialogue')"),
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_coalition",
        "coalition_role IN ('N/A (Individual)', 'Lead Engager', 'Co-Lead', 'Active Participant', 'Passive Signatory')",
    ),
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_status",
        "review_status IN ('Draft', 'Staged', 'Pending_Four_Eyes', 'Ratified', 'Rejected')",
    ),
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_four_eyes",
        "NOT four_eyes_required OR ratified_by IS NULL "
        f"OR (length({_btrim('ratified_by')}) > 0 AND lower({_btrim('ratified_by')}) <> lower({_btrim('analyst_id')}))",
    ),
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_no_model",
        f"lower({_btrim('analyst_id')}) <> 'model' "
        f"AND (ratified_by IS NULL OR lower({_btrim('ratified_by')}) <> 'model')",
    ),
    (
        "stw_selection_reviews",
        "ck_stw_selection_reviews_nonblank_actors",
        f"length({_btrim('analyst_id')}) > 0 "
        f"AND (ratified_by IS NULL OR length({_btrim('ratified_by')}) > 0)",
    ),
    # stw_programme_lifecycle_events
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_company_ref",
        "company_uuid IS NOT NULL OR legacy_issuer_id IS NOT NULL",
    ),
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_action",
        "action IN ('INCLUDE', 'CONTINUE', 'TERMINATE', 'DECLINE_MONITOR', 'PROPOSE', 'REMOVE')",
    ),
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_exit_reason_code",
        "exit_reason_code IS NULL OR exit_reason_code IN ("
        "'objectives_met', 'below_threshold_divested', 'unresponsive_exhausted', "
        "'exclusion_referral', 'consolidated')",
    ),
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_terminate_exit_code",
        "action <> 'TERMINATE' OR exit_reason_code IS NOT NULL",
    ),
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_four_eyes",
        f"validator_id IS NULL OR (length({_btrim('validator_id')}) > 0 "
        f"AND lower({_btrim('validator_id')}) <> lower({_btrim('actor_id')}))",
    ),
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_no_model",
        f"lower({_btrim('actor_id')}) <> 'model' "
        f"AND (validator_id IS NULL OR lower({_btrim('validator_id')}) <> 'model')",
    ),
    (
        "stw_programme_lifecycle_events",
        "ck_stw_lifecycle_nonblank_actors",
        f"length({_btrim('actor_id')}) > 0 "
        f"AND (validator_id IS NULL OR length({_btrim('validator_id')}) > 0)",
    ),
    # stw_tier_assignments
    (
        "stw_tier_assignments",
        "ck_stw_tier_assignments_kind",
        "record_kind IN ('assignment', 'bilateral_pick', 'bilateral_withdraw')",
    ),
    (
        "stw_tier_assignments",
        "ck_stw_tier_assignments_tier",
        "tier IS NULL OR tier IN ("
        "'bilateral', 'letter', 'monitor', 'thematic_collaborative', "
        "'priority_bilateral', 'scaled_baseline', 'systemic')",
    ),
    (
        "stw_tier_assignments",
        "ck_stw_tier_assignments_no_model",
        f"lower({_btrim('decided_by')}) <> 'model' "
        f"AND (validator_by IS NULL OR lower({_btrim('validator_by')}) <> 'model')",
    ),
    (
        "stw_tier_assignments",
        "ck_stw_tier_assignments_nonblank_actors",
        f"length({_btrim('decided_by')}) > 0 "
        f"AND (validator_by IS NULL OR length({_btrim('validator_by')}) > 0)",
    ),
    # stw_policy_versions
    (
        "stw_policy_versions",
        "ck_stw_policy_versions_scope",
        "scope = 'house' OR scope LIKE 'client:%' OR scope LIKE 'theme:%'",
    ),
    ("stw_policy_versions", "ck_stw_policy_versions_version", "version >= 0"),
    (
        "stw_policy_versions",
        "ck_stw_policy_versions_four_eyes",
        f"activated_by IS NULL OR (length({_btrim('activated_by')}) > 0 "
        f"AND (lower({_btrim('activated_by')}) <> lower({_btrim('saved_by')}) "
        "OR (scope LIKE 'theme:%' AND COALESCE(activation_path, '') = 'owner_edit')))",
    ),
    (
        "stw_policy_versions",
        "ck_stw_policy_versions_no_model",
        f"lower({_btrim('saved_by')}) <> 'model' "
        f"AND (activated_by IS NULL OR lower({_btrim('activated_by')}) <> 'model')",
    ),
    (
        "stw_policy_versions",
        "ck_stw_policy_versions_nonblank_actors",
        f"length({_btrim('saved_by')}) > 0 "
        f"AND (activated_by IS NULL OR length({_btrim('activated_by')}) > 0)",
    ),
    # stw_notes
    ("stw_notes", "ck_stw_notes_text_len", f"length({_btrim('text')}) BETWEEN 1 AND 2000"),
    ("stw_notes", "ck_stw_notes_no_model", f"lower({_btrim('author_id')}) <> 'model'"),
    ("stw_notes", "ck_stw_notes_nonblank_actor", f"length({_btrim('author_id')}) > 0"),
    # stw_triggers
    ("stw_triggers", "ck_stw_triggers_severity", "severity IN ('low', 'medium', 'high')"),
    ("stw_triggers", "ck_stw_triggers_status", "status IN ('open', 'acknowledged', 'resolved')"),
    ("stw_triggers", "ck_stw_triggers_no_model", f"decided_by IS NULL OR lower({_btrim('decided_by')}) <> 'model'"),
    ("stw_triggers", "ck_stw_triggers_nonblank_actor", f"decided_by IS NULL OR length({_btrim('decided_by')}) > 0"),
    # stw_client_exceptions
    (
        "stw_client_exceptions",
        "ck_stw_client_exceptions_type",
        "exception_type IN ("
        "'escalation_override', 'voting_override', 'exclusion_list', "
        "'programme_override', 'threshold_override', 'reporting_overlay')",
    ),
    (
        "stw_client_exceptions",
        "ck_stw_client_exceptions_kind",
        "kind IS NULL OR kind IN ("
        "'tier_higher', 'tier_lower', 'escalation_higher', "
        "'vote_expectation_differs', 'vote_inconsistent')",
    ),
    (
        "stw_client_exceptions",
        "ck_stw_client_exceptions_status",
        "status IN ('open', 'acknowledged', 'resolved', 'dismissed', 'pending', 'active', 'expired')",
    ),
    (
        "stw_client_exceptions",
        "ck_stw_client_exceptions_decision",
        "decision IN ('pending', 'adopt', 'decline', 'active', 'expired')",
    ),
    (
        "stw_client_exceptions",
        "ck_stw_client_exceptions_no_model",
        f"decided_by IS NULL OR lower({_btrim('decided_by')}) <> 'model'",
    ),
    (
        "stw_client_exceptions",
        "ck_stw_client_exceptions_nonblank_actor",
        f"decided_by IS NULL OR length({_btrim('decided_by')}) > 0",
    ),
    # stw_report_runs
    (
        "stw_report_runs",
        "ck_stw_report_runs_layer",
        "report_layer IN ('layer_a_external', 'layer_a_internal_audit', 'layer_b_narrative', "
        "'client_packet', 'regulatory_packet')",
    ),
    ("stw_report_runs", "ck_stw_report_runs_audience", "audience IN ('external', 'internal_audit')"),
    ("stw_report_runs", "ck_stw_report_runs_e8_status", "e8_style_status IN ('not_applicable', 'clean', 'flagged', 'cleared')"),
    ("stw_report_runs", "ck_stw_report_runs_format", "export_format IN ('json', 'csv', 'md', 'pdf', 'pptx')"),
    ("stw_report_runs", "ck_stw_report_runs_e8_gate", "ratified_by IS NULL OR e8_style_status <> 'flagged'"),
    (
        "stw_report_runs",
        "ck_stw_report_runs_no_model",
        f"lower({_btrim('generated_by')}) <> 'model' "
        f"AND (ratified_by IS NULL OR lower({_btrim('ratified_by')}) <> 'model') "
        f"AND (approved_by IS NULL OR lower({_btrim('approved_by')}) <> 'model') "
        f"AND (e8_cleared_by IS NULL OR lower({_btrim('e8_cleared_by')}) <> 'model')",
    ),
    (
        "stw_report_runs",
        "ck_stw_report_runs_nonblank_actors",
        f"length({_btrim('generated_by')}) > 0 "
        f"AND (ratified_by IS NULL OR length({_btrim('ratified_by')}) > 0) "
        f"AND (approved_by IS NULL OR length({_btrim('approved_by')}) > 0) "
        f"AND (e8_cleared_by IS NULL OR length({_btrim('e8_cleared_by')}) > 0)",
    ),
)

_ROLE_CAP_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION enforce_stw_evidence_role_cap()
RETURNS TRIGGER AS $$
DECLARE
    v_obj_engagement_id TEXT;
    v_max_allowed SMALLINT;
    v_role TEXT;
BEGIN
    SELECT engagement_id
      INTO v_obj_engagement_id
      FROM stw_objectives
     WHERE objective_id = NEW.objective_id;

    IF v_obj_engagement_id IS NULL OR v_obj_engagement_id <> NEW.engagement_id THEN
        RAISE EXCEPTION 'Objective % belongs to engagement %, not %',
            NEW.objective_id, COALESCE(v_obj_engagement_id, '<missing>'), NEW.engagement_id
            USING ERRCODE = '23514';
    END IF;

    SELECT max_allowed_influence, coalition_role
      INTO v_max_allowed, v_role
      FROM stw_engagements
     WHERE engagement_id = NEW.engagement_id;

    IF v_max_allowed IS NOT NULL AND NEW.influence_level > v_max_allowed THEN
        RAISE EXCEPTION 'Influence level % exceeds max_allowed_influence % for coalition_role % (engagement_id=%)',
            NEW.influence_level, v_max_allowed, v_role, NEW.engagement_id
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

_ROLE_CAP_TRIGGER_DROP_SQL = "DROP TRIGGER IF EXISTS trg_stw_evidence_role_cap ON stw_evidence_assessments;"

_ROLE_CAP_TRIGGER_CREATE_SQL = """
CREATE TRIGGER trg_stw_evidence_role_cap
    BEFORE INSERT OR UPDATE ON stw_evidence_assessments
    FOR EACH ROW
    EXECUTE FUNCTION enforce_stw_evidence_role_cap();
"""

_ENGAGEMENT_ROLE_CAP_DOWNGRADE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION enforce_stw_engagement_role_cap_downgrade()
RETURNS TRIGGER AS $$
DECLARE
    v_new_max SMALLINT;
    v_max_existing SMALLINT;
BEGIN
    v_new_max := CASE
        WHEN NEW.coalition_role = 'Passive Signatory' THEN 2
        WHEN NEW.coalition_role = 'Active Participant' THEN 4
        ELSE 5
    END;

    SELECT MAX(influence_level)
      INTO v_max_existing
      FROM stw_evidence_assessments
     WHERE engagement_id = NEW.engagement_id;

    IF v_max_existing IS NOT NULL AND v_max_existing > v_new_max THEN
        RAISE EXCEPTION 'Cannot downgrade coalition_role to % (max_allowed_influence=%) while engagement % has evidence assessment at influence_level %',
            NEW.coalition_role, v_new_max, NEW.engagement_id, v_max_existing
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

_ENGAGEMENT_ROLE_CAP_TRIGGER_DROP_SQL = (
    "DROP TRIGGER IF EXISTS trg_stw_engagement_role_cap_downgrade ON stw_engagements;"
)

_ENGAGEMENT_ROLE_CAP_TRIGGER_CREATE_SQL = """
CREATE TRIGGER trg_stw_engagement_role_cap_downgrade
    BEFORE UPDATE OF coalition_role, collaboration_mode ON stw_engagements
    FOR EACH ROW
    EXECUTE FUNCTION enforce_stw_engagement_role_cap_downgrade();
"""

_OBJECTIVE_REPARENT_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION enforce_stw_objective_engagement_reparent()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.engagement_id IS DISTINCT FROM OLD.engagement_id
       AND EXISTS (
           SELECT 1
             FROM stw_evidence_assessments
            WHERE objective_id = OLD.objective_id
       ) THEN
        RAISE EXCEPTION 'Cannot reparent objective % from engagement % to % while evidence assessments exist',
            OLD.objective_id, OLD.engagement_id, NEW.engagement_id
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

_OBJECTIVE_REPARENT_TRIGGER_DROP_SQL = (
    "DROP TRIGGER IF EXISTS trg_stw_objective_engagement_reparent ON stw_objectives;"
)

_OBJECTIVE_REPARENT_TRIGGER_CREATE_SQL = """
CREATE TRIGGER trg_stw_objective_engagement_reparent
    BEFORE UPDATE OF engagement_id ON stw_objectives
    FOR EACH ROW
    EXECUTE FUNCTION enforce_stw_objective_engagement_reparent();
"""

_VOICE_L3_UNVALIDATED_SQL = (
    "e.influence_level >= 3 AND ("
    "e.validation_status <> 'Approved' "
    "OR e.assessed_by IS NULL "
    f"OR length({_btrim('e.assessed_by')}) = 0 "
    "OR e.validator_name IS NULL "
    f"OR length({_btrim('e.validator_name')}) = 0 "
    f"OR lower({_btrim('e.validator_name')}) = lower({_btrim('e.assessed_by')})"
    ")"
)

_VOICE_HELD_SQL = f"({_VOICE_L3_UNVALIDATED_SQL} OR e.influence_level > c.max_allowed_influence)"

_VOICE_CTES_SQL = """
WITH company_ids AS (
    SELECT
        company_id,
        MIN(value) FILTER (WHERE scheme = 'LEI')  AS lei,
        MIN(value) FILTER (WHERE scheme = 'ISIN') AS isin
    FROM company_identifiers
    WHERE valid_to IS NULL
      AND scheme IN ('LEI', 'ISIN')
    GROUP BY company_id
),
activity_rollup AS (
    SELECT
        objective_id,
        COUNT(*) AS total_activities,
        COUNT(*) FILTER (
            WHERE e6_interaction_type = 'advocacy_pressure'
               OR interaction_type = 'advocacy_pressure'
        ) AS advocacy_activities,
        MAX(COALESCE(activity_date, occurred_at::date)) AS last_activity_date
    FROM stw_activities
    WHERE objective_id IS NOT NULL
    GROUP BY objective_id
),
latest_evidence AS (
    SELECT DISTINCT ON (objective_id, engagement_id) *
    FROM stw_evidence_assessments
    ORDER BY objective_id, engagement_id, assessment_date DESC, created_at DESC, assessment_id DESC
),
vote_rollup AS (
    SELECT
        l.objective_id,
        COUNT(DISTINCT vd.decision_id) AS linked_votes_count,
        COUNT(DISTINCT vd.decision_id) FILTER (
            WHERE vd.against_management IS TRUE
               OR upper(COALESCE(vd.for_against_management, '')) = 'AGAINST'
        ) AS votes_against_mgmt,
        STRING_AGG(
            DISTINCT COALESCE(
                NULLIF(vd.source_accession, ''),
                NULLIF(vm.source_accession, ''),
                CASE
                    WHEN vm.external_id ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}:'
                    THEN split_part(vm.external_id, ':', 1)
                END
            ),
            '; '
            ORDER BY COALESCE(
                NULLIF(vd.source_accession, ''),
                NULLIF(vm.source_accession, ''),
                CASE
                    WHEN vm.external_id ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}:'
                    THEN split_part(vm.external_id, ':', 1)
                END
            )
        ) AS sec_npx_accessions
    FROM stw_objective_vote_links l
    JOIN vote_items vi ON vi.item_id = l.vote_item_id
    JOIN vote_meetings vm ON vm.meeting_id = vi.meeting_id
    LEFT JOIN vote_decisions vd ON vd.item_id = vi.item_id
    GROUP BY l.objective_id
)
"""

_VOICE_SELECT_PREFIX_SQL = """
SELECT
    c.engagement_id                                                               AS case_id,
    c.company_uuid                                                                AS company_id,
    co.name                                                                       AS issuer_name,
    cid.lei                                                                       AS lei,
    cid.isin                                                                      AS isin,
    co.sector                                                                     AS sector,
    co.country                                                                    AS domicile,
    c.coverage_tier                                                               AS coverage_tier,
    COALESCE(c.selection_date, c.started_at::date)                                AS selection_date,
    c.selection_rule_ref                                                          AS selection_rule_ref,
    c.interaction_class                                                           AS interaction_class,
    c.voice_eligible                                                              AS voice_eligible,
    c.collaboration_mode                                                          AS collaboration_mode,
    c.coalition_name                                                              AS coalition_name,
    c.coalition_role                                                              AS coalition_role,
    c.max_allowed_influence                                                       AS max_allowed_influence_cap,
    (e.influence_level IS NULL OR e.influence_level <= c.max_allowed_influence)   AS role_cap_check_pass,
    c.current_escalation_step                                                     AS current_escalation_step,
    COALESCE(
        c.case_status,
        CASE lower(c.status)
            WHEN 'open'     THEN 'Active'
            WHEN 'stalled'  THEN 'Stalled'
            WHEN 'resolved' THEN 'Closed - Achieved'
            WHEN 'closed'   THEN 'Closed - Unachieved'
            ELSE c.status
        END
    )                                                                             AS case_status,
    o.objective_id                                                                AS objective_id,
    o.library_code                                                                AS library_code,
    o.esg_pillar                                                                  AS esg_pillar,
    o.esg_theme                                                                   AS esg_theme,
    COALESCE(o.ambition_level, INITCAP(o.objective_type))                         AS ambition_level,
    o.description                                                                 AS objective_description,
    o.house_expectation                                                           AS house_expectation,
    o.current_performance                                                         AS current_performance,
    o.milestone_progress_pct                                                      AS milestone_progress_pct,
    COALESCE(
        o.objective_status,
        CASE lower(o.status)
            WHEN 'initiated'   THEN 'Open'
            WHEN 'in_progress' THEN 'In Progress'
            WHEN 'closed'      THEN 'Closed - Achieved'
            WHEN 'abandoned'   THEN 'Closed - Unachieved'
            ELSE o.status
        END
    )                                                                             AS objective_status,
    COALESCE(a.total_activities, 0)                                               AS total_activities,
    COALESCE(a.advocacy_activities, 0)                                            AS advocacy_activities,
    a.last_activity_date                                                          AS last_activity_date,
    COALESCE(v.linked_votes_count, 0)                                             AS linked_votes_count,
    COALESCE(v.votes_against_mgmt, 0)                                             AS votes_against_mgmt,
    v.sec_npx_accessions                                                          AS sec_npx_accessions,
    e.assessment_id                                                               AS assessment_id,
    e.assessment_date                                                             AS assessment_date,
    e.assessed_by                                                                 AS assessed_by,
    e.investor_described_outputs                                                  AS triad_investor_outputs,
    e.company_acknowledgment                                                      AS triad_company_acknowledgment,
    e.verifiable_outcomes                                                         AS triad_verifiable_outcomes,
    e.external_confounders                                                        AS external_confounders,
    e.supporting_artifact_ref                                                     AS supporting_artifact_ref,
"""

_VOICE_SELECT_SUFFIX_SQL = f"""
    COALESCE(e.validation_required, FALSE)                                        AS validation_required_l3_plus,
    COALESCE(e.validation_status, 'Unscored')                                     AS validation_status,
    e.validator_name                                                              AS validator_name,
    e.validation_date                                                             AS validation_date,
    CASE
        WHEN e.assessment_id IS NULL THEN NULL
        WHEN {_VOICE_HELD_SQL} THEN NULL
        ELSE e.influence_level
    END                                                                           AS reportable_influence_level,
    CASE
        WHEN e.assessment_id IS NULL THEN 'IN PROGRESS - UNSCORED'
        WHEN e.influence_level > c.max_allowed_influence THEN 'HELD - ROLE CAP EXCEEDED'
        WHEN e.influence_level >= 3 AND e.validation_status = 'Revision Requested' THEN 'REVISION REQUESTED'
        WHEN {_VOICE_L3_UNVALIDATED_SQL} THEN 'HELD - PENDING VALIDATION'
        ELSE 'REPORTABLE'
    END                                                                           AS reporting_gate_status,
    CASE
        WHEN NOT c.voice_eligible THEN 'N/A (Dialogue)'
        WHEN e.assessment_id IS NULL OR {_VOICE_HELD_SQL} THEN 'Pending Assessment'
        WHEN e.influence_level >= 4 AND COALESCE(o.ambition_level, INITCAP(o.objective_type)) IN ('Strategic', 'Operational') THEN 'Transformation'
        WHEN e.influence_level >= 3 THEN 'Contributory'
        ELSE 'Signal'
    END                                                                           AS derived_voice_category,
    CASE
        WHEN NOT c.voice_eligible THEN 'voice_eligible=FALSE (Dialogue) -> Excluded'
        WHEN e.assessment_id IS NULL THEN 'voice_eligible=TRUE & unscored -> Pending Assessment'
        WHEN {_VOICE_HELD_SQL} THEN 'voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)'
        WHEN e.influence_level >= 4 AND COALESCE(o.ambition_level, INITCAP(o.objective_type)) IN ('Strategic', 'Operational') THEN 'voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation'
        WHEN e.influence_level >= 3 THEN 'voice_eligible=TRUE & validated L3 -> Contributory'
        ELSE 'voice_eligible=TRUE & L1-L2 -> Signal'
    END                                                                           AS voice_derivation_formula
"""

_VOICE_FROM_SQL = """
FROM stw_engagements c
JOIN companies co ON co.id = c.company_uuid
LEFT JOIN company_ids cid ON cid.company_id = co.id
JOIN stw_objectives o ON o.engagement_id = c.engagement_id
LEFT JOIN activity_rollup a ON a.objective_id = o.objective_id
LEFT JOIN latest_evidence e ON e.objective_id = o.objective_id AND e.engagement_id = c.engagement_id
LEFT JOIN vote_rollup v ON v.objective_id = o.objective_id
"""

VIEW_VOICE_LAYER_A_EXTERNAL_SQL = (
    "CREATE OR REPLACE VIEW v_voice_layer_a_external AS\n"
    + _VOICE_CTES_SQL
    + _VOICE_SELECT_PREFIX_SQL
    + f"""    CASE
        WHEN e.assessment_id IS NULL THEN NULL
        WHEN {_VOICE_HELD_SQL}
            THEN 'Held pending four-eyes validation'
        ELSE e.influence_rationale
    END                                                                           AS influence_rationale,
"""
    + _VOICE_SELECT_SUFFIX_SQL
    + _VOICE_FROM_SQL
    + "WHERE c.voice_eligible = TRUE;"
)

VIEW_VOICE_LAYER_A_INTERNAL_AUDIT_SQL = (
    "CREATE OR REPLACE VIEW v_voice_layer_a_internal_audit AS\n"
    + _VOICE_CTES_SQL
    + _VOICE_SELECT_PREFIX_SQL
    + "    e.influence_rationale                                                         AS influence_rationale,\n"
    + _VOICE_SELECT_SUFFIX_SQL
    + ",\n    e.influence_level                                                             AS proposed_influence_level\n"
    + _VOICE_FROM_SQL
    + ";"
)

VIEW_PORTFOLIO_ISSUER_RISK_HOTSPOTS_SQL = """
CREATE OR REPLACE VIEW v_portfolio_issuer_risk_hotspots AS
WITH latest_per_portfolio AS (
    SELECT
        portfolio_id,
        MAX(as_of_date) AS as_of_date
    FROM holdings
    WHERE kind = 'portfolio'
    GROUP BY portfolio_id
),
holding_rollup AS (
    SELECT
        COALESCE(h.company_id, s.company_uuid)                                     AS company_id,
        MAX(h.as_of_date)                                                          AS as_of,
        SUM(h.market_value_eur)                                                    AS aggregated_eur,
        SUM(h.market_value_eur) FILTER (
            WHERE lower(s.asset_class) = 'equity'
        )                                                                          AS equity_eur,
        SUM(h.market_value_eur) FILTER (
            WHERE lower(s.asset_class) IN ('corporate_bond', 'government_bond', 'fixed_income', 'fixed income', 'bond')
        )                                                                          AS fixed_income_eur,
        COUNT(DISTINCT h.portfolio_id)                                             AS portfolios_holding,
        ARRAY_AGG(DISTINCT h.portfolio_id ORDER BY h.portfolio_id)                 AS portfolio_ids
    FROM holdings h
    JOIN latest_per_portfolio lpp
      ON lpp.portfolio_id = h.portfolio_id
     AND lpp.as_of_date = h.as_of_date
    JOIN securities s ON s.security_id = h.security_id
    WHERE h.kind = 'portfolio'
      AND COALESCE(h.company_id, s.company_uuid) IS NOT NULL
    GROUP BY COALESCE(h.company_id, s.company_uuid)
),
company_ids AS (
    SELECT
        company_id,
        MIN(value) FILTER (WHERE scheme = 'LEI')  AS lei,
        MIN(value) FILTER (WHERE scheme = 'ISIN') AS isin
    FROM company_identifiers
    WHERE valid_to IS NULL
      AND scheme IN ('LEI', 'ISIN')
    GROUP BY company_id
),
latest_climate AS (
    SELECT DISTINCT ON (company_id, field_id)
        company_id,
        field_id,
        COALESCE(
            canonical_value,
            CASE
                WHEN jsonb_typeof(value) = 'number'
                    THEN (value #>> '{}')::numeric
                WHEN jsonb_typeof(value) = 'string'
                     AND btrim(value #>> '{}', E' \\t\\n\\r\\f\\x0b\\u00a0') ~ '^[+-]?([0-9]{1,20}(\\.[0-9]{0,20})?|\\.[0-9]{1,20})([eE][+-]?[0-9]{1,3})?$'
                    THEN btrim(value #>> '{}', E' \\t\\n\\r\\f\\x0b\\u00a0')::numeric
                ELSE NULL
            END
        ) AS numeric_value
    FROM field_observations
    WHERE field_id IN (
        'climate_carbon_intensity',
        'financed_emissions_factor',
        'walk_score',
        'talk_score',
        'composite_risk_score'
    )
      AND value_state IN ('found', 'zero')
    ORDER BY company_id, field_id, period_end DESC NULLS LAST, created_at DESC, id DESC
),
climate_pivot AS (
    SELECT
        company_id,
        MAX(numeric_value) FILTER (WHERE field_id = 'climate_carbon_intensity')  AS waci_tco2e_per_eur_m,
        MAX(numeric_value) FILTER (WHERE field_id = 'financed_emissions_factor') AS financed_per_eur_m,
        MAX(numeric_value) FILTER (WHERE field_id = 'walk_score')                AS walk_score,
        MAX(numeric_value) FILTER (WHERE field_id = 'talk_score')                AS talk_score,
        MAX(numeric_value) FILTER (WHERE field_id = 'composite_risk_score')      AS composite_risk_score
    FROM latest_climate
    GROUP BY company_id
),
active_engagement AS (
    SELECT DISTINCT ON (company_uuid)
        company_uuid,
        coverage_tier,
        current_escalation_step
    FROM stw_engagements
    WHERE company_uuid IS NOT NULL
      AND (
          case_status IN ('Active', 'Stalled', 'Escalated')
          OR (case_status IS NULL AND lower(COALESCE(status, '')) IN ('open', 'stalled'))
      )
    ORDER BY
        company_uuid,
        CASE lower(COALESCE(coverage_tier, ''))
            WHEN 'bilateral'     THEN 1
            WHEN 'collaborative' THEN 2
            WHEN 'letter'        THEN 3
            WHEN 'routine'       THEN 4
            WHEN 'monitor'       THEN 5
            ELSE 6
        END,
        current_escalation_step DESC,
        updated_at DESC NULLS LAST,
        engagement_id DESC
)
SELECT
    hr.as_of                                                                                AS as_of,
    hr.company_id                                                                           AS company_id,
    co.name                                                                                 AS issuer_name,
    co.sector                                                                               AS sector,
    co.country                                                                              AS region,
    ROUND(COALESCE(hr.aggregated_eur, 0)::numeric, 2)                                       AS aggregated_eur,
    ROUND(COALESCE(hr.equity_eur, 0)::numeric, 2)                                           AS equity_eur,
    ROUND(COALESCE(hr.fixed_income_eur, 0)::numeric, 2)                                     AS fixed_income_eur,
    hr.portfolios_holding                                                                   AS portfolios_holding,
    hr.portfolio_ids                                                                        AS portfolio_ids,
    cp.waci_tco2e_per_eur_m                                                                 AS waci_tco2e_per_eur_m,
    ROUND(((COALESCE(hr.aggregated_eur, 0)::numeric / 1000000.0) * COALESCE(cp.financed_per_eur_m, 0))::numeric, 2)
                                                                                            AS financed_emissions_ktco2e,
    GREATEST(0::numeric, COALESCE(cp.talk_score, 0) - COALESCE(cp.walk_score, 0))           AS walk_talk_gap,
    cp.composite_risk_score                                                                 AS composite_risk_score,
    ae.coverage_tier                                                                        AS coverage_tier,
    ae.current_escalation_step                                                              AS current_escalation_step,
    (COALESCE(cp.composite_risk_score, 0) >= 72 AND ROUND(COALESCE(hr.aggregated_eur, 0)::numeric, 2) >= 105000000)
                                                                                            AS is_critical_hotspot
FROM holding_rollup hr
JOIN companies co ON co.id = hr.company_id
LEFT JOIN climate_pivot cp ON cp.company_id = hr.company_id
LEFT JOIN active_engagement ae ON ae.company_uuid = hr.company_id;
"""


def _ensure_not_null(conn: Connection, table: str, column: str, default_sql: str) -> None:
    from sqlalchemy import text

    conn.execute(text(f'ALTER TABLE {table} ALTER COLUMN "{column}" SET DEFAULT {default_sql}'))
    conn.execute(text(f'UPDATE {table} SET "{column}" = {default_sql} WHERE "{column}" IS NULL'))
    conn.execute(text(f'ALTER TABLE {table} ALTER COLUMN "{column}" SET NOT NULL'))


def _ensure_generated_column(conn: Connection, table: str, column: str, col_type: str, expr: str) -> None:
    from sqlalchemy import text

    row = conn.execute(
        text(
            """
            SELECT a.attgenerated, a.attnotnull
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema()
              AND c.relname = :table
              AND a.attname = :column
              AND a.attnum > 0
              AND NOT a.attisdropped
            """
        ),
        {"table": table, "column": column},
    ).first()
    if row is None:
        conn.execute(text(f'ALTER TABLE {table} ADD COLUMN "{column}" {col_type} GENERATED ALWAYS AS ({expr}) STORED NOT NULL'))
        return
    attgenerated, attnotnull = row
    if attgenerated != "s":
        conn.execute(text("DROP VIEW IF EXISTS v_voice_layer_a_external, v_voice_layer_a_internal_audit"))
        conn.execute(text(f'ALTER TABLE {table} DROP COLUMN "{column}"'))
        conn.execute(text(f'ALTER TABLE {table} ADD COLUMN "{column}" {col_type} GENERATED ALWAYS AS ({expr}) STORED NOT NULL'))
        return
    if not attnotnull:
        conn.execute(text(f'ALTER TABLE {table} ALTER COLUMN "{column}" SET NOT NULL'))


def _ensure_fk(conn: Connection, table: str, name: str, column: str, target: str, on_delete: str | None) -> None:
    from sqlalchemy import text

    if conn.execute(text("SELECT 1 FROM pg_constraint WHERE conname = :n"), {"n": name}).first():
        return
    suffix = f" ON DELETE {on_delete}" if on_delete else ""
    conn.execute(text(f'ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY ("{column}") REFERENCES {target}{suffix}'))


def _ensure_check(conn: Connection, table: str, name: str, expr: str) -> None:
    from sqlalchemy import text

    if conn.execute(text("SELECT 1 FROM pg_constraint WHERE conname = :n"), {"n": name}).first():
        return
    conn.execute(text(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expr})"))


def _replace_check(conn: Connection, table: str, name: str, expr: str) -> None:
    from sqlalchemy import text

    conn.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}"))
    conn.execute(text(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expr})"))


def seed_builtin_programmes(conn: Connection) -> int:
    """Idempotently seed the 6 built-in StewardIQ programmes in ``stw_programmes``."""
    from sqlalchemy import text

    inserted = 0
    stmt = text(
        "INSERT INTO stw_programmes (programme_id, label, description, fir_theme, built_in, active)"
        " VALUES (:programme_id, :label, :description, :fir_theme, TRUE, TRUE)"
        " ON CONFLICT (programme_id) DO NOTHING"
    )
    for programme_id, label, description, fir_theme in BUILTIN_PROGRAMMES:
        res = conn.execute(
            stmt,
            {
                "programme_id": programme_id,
                "label": label,
                "description": description,
                "fir_theme": fir_theme,
            },
        )
        inserted += max(res.rowcount or 0, 0)
    return inserted


def _extend_existing_tables(conn: Connection) -> None:
    from sqlalchemy import text

    for table, column, default_sql in _NOT_NULL_BACKFILLS:
        _ensure_not_null(conn, table, column, default_sql)
    for table, column, default_sql in _OPTIONAL_DEFAULTS:
        conn.execute(text(f'ALTER TABLE {table} ALTER COLUMN "{column}" SET DEFAULT {default_sql}'))
    for table, column, col_type, expr in _GENERATED_COLUMNS:
        _ensure_generated_column(conn, table, column, col_type, expr)
    for table, name, column, target, on_delete in _EXTENDED_FKS:
        _ensure_fk(conn, table, name, column, target, on_delete)
    for idx_sql in _EXTENDED_INDEXES:
        conn.execute(text(idx_sql))


def _governance_constraints(conn: Connection) -> None:
    for table, name, expr in _GOVERNANCE_CHECKS:
        _ensure_check(conn, table, name, expr)


def _role_cap_trigger(conn: Connection) -> None:
    from sqlalchemy import text

    conn.execute(text(_ROLE_CAP_FUNCTION_SQL))
    conn.execute(text(_ROLE_CAP_TRIGGER_DROP_SQL))
    conn.execute(text(_ROLE_CAP_TRIGGER_CREATE_SQL))
    conn.execute(text(_ENGAGEMENT_ROLE_CAP_DOWNGRADE_FUNCTION_SQL))
    conn.execute(text(_ENGAGEMENT_ROLE_CAP_TRIGGER_DROP_SQL))
    conn.execute(text(_ENGAGEMENT_ROLE_CAP_TRIGGER_CREATE_SQL))
    conn.execute(text(_OBJECTIVE_REPARENT_FUNCTION_SQL))
    conn.execute(text(_OBJECTIVE_REPARENT_TRIGGER_DROP_SQL))
    conn.execute(text(_OBJECTIVE_REPARENT_TRIGGER_CREATE_SQL))


def _seed_programmes_step(conn: Connection) -> None:
    seed_builtin_programmes(conn)


def _create_stewardiq_views(conn: Connection) -> None:
    from sqlalchemy import text

    conn.execute(text("DROP VIEW IF EXISTS v_voice_layer_a_external, v_voice_layer_a_internal_audit, v_portfolio_issuer_risk_hotspots"))
    conn.execute(text(VIEW_VOICE_LAYER_A_EXTERNAL_SQL))
    conn.execute(text(VIEW_VOICE_LAYER_A_INTERNAL_AUDIT_SQL))
    conn.execute(text(VIEW_PORTFOLIO_ISSUER_RISK_HOTSPOTS_SQL))


def _harden_governance_v2(conn: Connection) -> None:
    """Replace governance CHECK constraints, refresh all 3 governance triggers, and refresh all 3 views."""
    for table, name, expr in _GOVERNANCE_CHECKS:
        _replace_check(conn, table, name, expr)
    _role_cap_trigger(conn)
    _create_stewardiq_views(conn)


def _harden_governance_v3(conn: Connection) -> None:
    """Enforce non-blank actor CHECKs across StewardIQ tables & stw_activities, install objective reparent guard, and refresh views."""
    for table, name, expr in _GOVERNANCE_CHECKS:
        _replace_check(conn, table, name, expr)
    _role_cap_trigger(conn)
    _create_stewardiq_views(conn)


def _set_fk_cascade(conn: Connection, table: str, column: str, ref_table: str, ref_col: str) -> None:
    from sqlalchemy import text

    rows = conn.execute(
        text(
            """
            SELECT c.conname
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY(c.conkey)
            WHERE n.nspname = current_schema()
              AND t.relname = :table
              AND a.attname = :column
              AND c.contype = 'f'
            """
        ),
        {"table": table, "column": column},
    ).fetchall()
    for (conname,) in rows:
        conn.execute(text(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "{conname}"'))
    fk_name = f"fk_{table}_{column}_cascade"
    conn.execute(
        text(
            f'ALTER TABLE {table} ADD CONSTRAINT "{fk_name}" '
            f'FOREIGN KEY ("{column}") REFERENCES {ref_table} ("{ref_col}") ON DELETE CASCADE'
        )
    )


def _align_contracts_v4(conn: Connection) -> None:
    """Align vote_item_id, vote_items.company_uuid, 17-col hotspots view, cascade FKs, and client/report columns."""
    from sqlalchemy import text

    conn.execute(
        text("DROP VIEW IF EXISTS v_voice_layer_a_external, v_voice_layer_a_internal_audit, v_portfolio_issuer_risk_hotspots")
    )
    has_old = conn.execute(
        text(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'stw_objective_vote_links'
              AND column_name = 'item_id'
            """
        )
    ).first()
    has_new = conn.execute(
        text(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'stw_objective_vote_links'
              AND column_name = 'vote_item_id'
            """
        )
    ).first()
    if has_old and not has_new:
        conn.execute(text("ALTER TABLE stw_objective_vote_links RENAME COLUMN item_id TO vote_item_id"))
        conn.execute(text("DROP INDEX IF EXISTS ix_stw_objective_vote_links_item_id"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_stw_objective_vote_links_vote_item_id ON stw_objective_vote_links (vote_item_id)"))

    conn.execute(text("ALTER TABLE vote_items ADD COLUMN IF NOT EXISTS company_uuid UUID"))
    conn.execute(text("ALTER TABLE stw_selection_reviews DROP CONSTRAINT IF EXISTS ck_stw_selection_reviews_ratified_by_req"))

    for col_ddl in (
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS domain TEXT",
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS subject_id TEXT",
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS evaluation_id TEXT",
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS house_evaluation_id TEXT",
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS kind TEXT",
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS detail JSONB NOT NULL DEFAULT '{}'::jsonb",
        "ALTER TABLE stw_client_exceptions ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'open'",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS report_id TEXT",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS period_start DATE",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS period_end DATE",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS as_of DATE",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS policy_versions JSONB NOT NULL DEFAULT '{}'::jsonb",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'draft'",
        "ALTER TABLE stw_report_runs ADD COLUMN IF NOT EXISTS approved_by TEXT",
        "ALTER TABLE stw_report_runs ALTER COLUMN report_run_id SET DEFAULT ('rep_' || substr(md5(random()::text || clock_timestamp()::text), 1, 12))",
        "ALTER TABLE stw_report_runs ALTER COLUMN report_layer SET DEFAULT 'layer_a_external'",
        "ALTER TABLE stw_report_runs ALTER COLUMN generated_by SET DEFAULT 'system'",
    ):
        conn.execute(text(col_ddl))

    for child in ("stw_objectives", "stw_activities", "stw_commitments", "stw_transitions", "stw_watch_topics", "stw_evidence_suggestions"):
        _set_fk_cascade(conn, child, "engagement_id", "stw_engagements", "engagement_id")
    for obj_child in ("stw_activities", "stw_commitments"):
        _set_fk_cascade(conn, obj_child, "objective_id", "stw_objectives", "objective_id")

    _extend_existing_tables(conn)
    _harden_governance_v3(conn)


def _finalize_vote_item_id_v5(conn: Connection) -> None:
    """Cleanly replace legacy item_id with vote_item_id PK + FK on stw_objective_vote_links."""
    from sqlalchemy import text

    has_old = conn.execute(
        text(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'stw_objective_vote_links'
              AND column_name = 'item_id'
            """
        )
    ).first()
    if has_old:
        conn.execute(text("DROP VIEW IF EXISTS v_voice_layer_a_external, v_voice_layer_a_internal_audit"))
        conn.execute(text("ALTER TABLE stw_objective_vote_links ADD COLUMN IF NOT EXISTS vote_item_id TEXT"))
        conn.execute(text("UPDATE stw_objective_vote_links SET vote_item_id = item_id WHERE vote_item_id IS NULL"))
        conn.execute(text("ALTER TABLE stw_objective_vote_links DROP CONSTRAINT IF EXISTS stw_objective_vote_links_pkey"))
        conn.execute(text("ALTER TABLE stw_objective_vote_links DROP CONSTRAINT IF EXISTS fk_stw_obj_vote_links_item_id"))
        conn.execute(text("DROP INDEX IF EXISTS ix_stw_objective_vote_links_item_id"))
        conn.execute(text("ALTER TABLE stw_objective_vote_links DROP COLUMN IF EXISTS item_id"))
        conn.execute(text("ALTER TABLE stw_objective_vote_links ALTER COLUMN vote_item_id SET NOT NULL"))
        conn.execute(
            text("ALTER TABLE stw_objective_vote_links ADD CONSTRAINT stw_objective_vote_links_pkey PRIMARY KEY (objective_id, vote_item_id)")
        )
        conn.execute(
            text(
                "ALTER TABLE stw_objective_vote_links ADD CONSTRAINT fk_stw_obj_vote_links_item_id "
                "FOREIGN KEY (vote_item_id) REFERENCES vote_items (item_id) ON DELETE CASCADE"
            )
        )
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_stw_objective_vote_links_vote_item_id ON stw_objective_vote_links (vote_item_id)")
        )
        _create_stewardiq_views(conn)


def _finalize_contracts_v6(conn: Connection) -> None:
    """Enforce Milestone Reached status, 17-col hotspots view (with as_of & portfolio_ids), and lifecycle review_id RESTRICT FK."""
    from sqlalchemy import text

    conn.execute(text("ALTER TABLE stw_programme_lifecycle_events DROP CONSTRAINT IF EXISTS fk_stw_lifecycle_review_id"))
    conn.execute(
        text(
            "ALTER TABLE stw_programme_lifecycle_events ADD CONSTRAINT fk_stw_lifecycle_review_id "
            "FOREIGN KEY (review_id) REFERENCES stw_selection_reviews (review_id) ON DELETE RESTRICT"
        )
    )
    _harden_governance_v3(conn)


def _enforce_not_null_defaults_v8(conn: Connection) -> None:
    """Backfill NULLs and enforce NOT NULL + server defaults on columns added via additive reconciliation."""
    from sqlalchemy import text

    for stmt in (
        "UPDATE stw_client_exceptions SET detail = '{}'::jsonb WHERE detail IS NULL",
        "ALTER TABLE stw_client_exceptions ALTER COLUMN detail SET DEFAULT '{}'::jsonb",
        "ALTER TABLE stw_client_exceptions ALTER COLUMN detail SET NOT NULL",
        "UPDATE stw_client_exceptions SET status = 'open' WHERE status IS NULL",
        "ALTER TABLE stw_client_exceptions ALTER COLUMN status SET DEFAULT 'open'",
        "ALTER TABLE stw_client_exceptions ALTER COLUMN status SET NOT NULL",
        "UPDATE stw_report_runs SET policy_versions = '{}'::jsonb WHERE policy_versions IS NULL",
        "ALTER TABLE stw_report_runs ALTER COLUMN policy_versions SET DEFAULT '{}'::jsonb",
        "ALTER TABLE stw_report_runs ALTER COLUMN policy_versions SET NOT NULL",
        "UPDATE stw_report_runs SET status = 'draft' WHERE status IS NULL",
        "ALTER TABLE stw_report_runs ALTER COLUMN status SET DEFAULT 'draft'",
        "ALTER TABLE stw_report_runs ALTER COLUMN status SET NOT NULL",
    ):
        conn.execute(text(stmt))


STEWARDIQ_STEP_SPECS: tuple[tuple[str, str, Callable[[Connection], None]], ...] = (
    (
        "stewardiq_extend_existing_tables",
        "Backfill StewardIQ NOT NULL defaults, STORED generated columns, FKs and indexes on existing stw_*/vote_* tables",
        _extend_existing_tables,
    ),
    (
        "stewardiq_governance_constraints",
        "Add idempotent FIR VOICE, E6 advocacy, Four-Eyes, lifecycle exit-reason and expectation CHECK constraints",
        _governance_constraints,
    ),
    (
        "stewardiq_role_cap_trigger",
        "Install BEFORE INSERT OR UPDATE role-cap, engagement downgrade, and objective reparent guard triggers",
        _role_cap_trigger,
    ),
    (
        "stewardiq_seed_programmes",
        "Seed 6 built-in StewardIQ programmes (climate, nature, governance, ai, supply_chain, norm_violations)",
        _seed_programmes_step,
    ),
    (
        "stewardiq_views",
        "Create deterministic SQL views v_voice_layer_a_external (52 cols), v_voice_layer_a_internal_audit (53 cols), and v_portfolio_issuer_risk_hotspots (17 cols)",
        _create_stewardiq_views,
    ),
    (
        "stewardiq_harden_governance_v2",
        "Replace governance CHECK constraints with full whitespace btrim/COALESCE/E6/L3+ validator gates, install engagement role-cap downgrade trigger, and refresh SQL views",
        _harden_governance_v2,
    ),
    (
        "stewardiq_harden_governance_v3",
        "Enforce non-blank actor CHECK constraints across STEWARDIQ tables & stw_activities, install objective engagement reparent trigger, and refresh SQL views",
        _harden_governance_v3,
    ),
    (
        "stewardiq_align_contracts_v4",
        "Align vote_item_id, vote_items.company_uuid, 17-col hotspots view, cascade FKs, objective NOT NULL/status CHECKs, and client/report run columns",
        _align_contracts_v4,
    ),
    (
        "stewardiq_finalize_vote_item_id_v5",
        "Drop legacy item_id and promote vote_item_id to NOT NULL PK+FK on stw_objective_vote_links",
        _finalize_vote_item_id_v5,
    ),
    (
        "stewardiq_finalize_contracts_v6",
        "Add Milestone Reached objective status, exact 17-col hotspots view (as_of..is_critical_hotspot), and RESTRICT FK on lifecycle review_id",
        _finalize_contracts_v6,
    ),
    (
        "stewardiq_objective_status_v7",
        "Add Off Track / On Track / At Risk to stw_objectives status CHECK constraints",
        _harden_governance_v3,
    ),
    (
        "stewardiq_not_null_defaults_v8",
        "Backfill and enforce NOT NULL defaults on stw_client_exceptions.{detail,status} and stw_report_runs.{policy_versions,status}",
        _enforce_not_null_defaults_v8,
    ),
    (
        "stewardiq_objective_status_v8",
        "Add Closed - Partially Achieved to stw_objectives status CHECK constraints",
        _harden_governance_v3,
    ),
    (
        "stewardiq_triggers_defaults_v9",
        "Relax NOT NULL and add defaults on stw_triggers.legacy_issuer_id, trigger_type, and theme",
        lambda conn: _triggers_defaults_v9(conn),
    ),
    (
        "stewardiq_worker_turn_heartbeats_v10",
        "Add worker_id and heartbeat_at columns to refine_turns and desk_turns for safe multi-worker turn reaping",
        lambda conn: _worker_turn_heartbeats_v10(conn),
    ),
)


def _triggers_defaults_v9(conn: Connection) -> None:
    from sqlalchemy import text

    for col, default_sql in (
        ("legacy_issuer_id", "''"),
        ("trigger_type", "'sla_stall'"),
        ("theme", "'climate'"),
    ):
        conn.execute(text(f'ALTER TABLE stw_triggers ALTER COLUMN "{col}" SET DEFAULT {default_sql}'))
        conn.execute(text(f'ALTER TABLE stw_triggers ALTER COLUMN "{col}" DROP NOT NULL'))


def _worker_turn_heartbeats_v10(conn: Connection) -> None:
    from sqlalchemy import text

    for tbl in ("refine_turns", "desk_turns"):
        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS worker_id TEXT"))
        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ"))

__all__ = [
    "BUILTIN_PROGRAMMES",
    "STEWARDIQ_STEP_SPECS",
    "VIEW_PORTFOLIO_ISSUER_RISK_HOTSPOTS_SQL",
    "VIEW_VOICE_LAYER_A_EXTERNAL_SQL",
    "VIEW_VOICE_LAYER_A_INTERNAL_AUDIT_SQL",
    "seed_builtin_programmes",
]
