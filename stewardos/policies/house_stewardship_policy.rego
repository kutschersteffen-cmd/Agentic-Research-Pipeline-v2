package stewardos.house_policy

import rego.v1

# Executable House Stewardship Voting Policy (Recommendation Only)
# Supports bespoke per-mandate thresholds via input.thresholds with house defaults.

max_director_boards := object.get(object.get(input, "thresholds", {}), "max_director_boards", 4)
max_ceo_boards := object.get(object.get(input, "thresholds", {}), "max_ceo_boards", 2)
min_board_independence_pct := object.get(object.get(input, "thresholds", {}), "min_board_independence_pct", 50)
min_stalled_days := object.get(object.get(input, "thresholds", {}), "min_stalled_days", 180)
max_ceo_pay_ratio := object.get(object.get(input, "thresholds", {}), "max_ceo_pay_ratio", 2.5)
min_prior_sop_pct := object.get(object.get(input, "thresholds", {}), "min_prior_sop_pct", 70)
max_auditor_tenure_years := object.get(object.get(input, "thresholds", {}), "max_auditor_tenure_years", 20)
max_non_audit_fee_pct := object.get(object.get(input, "thresholds", {}), "max_non_audit_fee_pct", 50)
min_transition_plan_score := object.get(object.get(input, "thresholds", {}), "min_transition_plan_score", 50)

# Rule HP-001: Director Overboarding (>4 public boards, or active CEO with >2 boards)
triggered_rules contains "HP-001_DIRECTOR_OVERBOARDING" if {
    input.resolution.category == "DIRECTOR_ELECTION"
    input.facts.director_public_boards > max_director_boards
}

triggered_rules contains "HP-001_CEO_OVERBOARDING" if {
    input.resolution.category == "DIRECTOR_ELECTION"
    input.facts.is_ceo_director == true
    input.facts.director_public_boards > max_ceo_boards
}

# Rule HP-002: Insufficient Board Independence (<50% independent directors)
triggered_rules contains "HP-002_BOARD_INDEPENDENCE" if {
    input.resolution.category == "DIRECTOR_ELECTION"
    input.facts.board_independence_pct < min_board_independence_pct
}

# Rule HP-003: Stalled Climate/Governance Engagement Escalation -> Vote AGAINST Board Chair
triggered_rules contains "HP-003_STALLED_ENGAGEMENT_ESCALATION" if {
    input.resolution.category == "DIRECTOR_ELECTION"
    input.engagement.stalled_days >= min_stalled_days
    input.engagement.escalation_triggered == true
}

# Rule HP-004: Say-on-Pay Misalignment (CEO pay > 2.5x peer median OR prior support < 70%)
triggered_rules contains "HP-004_SAY_ON_PAY_EXCESSIVE" if {
    input.resolution.category == "SAY_ON_PAY"
    input.facts.ceo_pay_vs_peer_ratio > max_ceo_pay_ratio
}

triggered_rules contains "HP-004_SAY_ON_PAY_LOW_PRIOR_SUPPORT" if {
    input.resolution.category == "SAY_ON_PAY"
    input.facts.prior_say_on_pay_support_pct < min_prior_sop_pct
}

# Rule HP-005: Excessive Auditor Tenure (>20 years AND non-audit fees > 50%)
triggered_rules contains "HP-005_AUDITOR_INDEPENDENCE" if {
    input.resolution.category == "AUDITOR_RATIFICATION"
    input.facts.auditor_tenure_years > max_auditor_tenure_years
    input.facts.non_audit_fee_pct > max_non_audit_fee_pct
}

# Rule HP-006: Support Credible Climate Transition Shareholder Proposals
triggered_rules contains "HP-006_CLIMATE_PROPOSAL_SUPPORT" if {
    input.resolution.category == "CLIMATE_TRANSITION"
    input.resolution.proponent == "SHAREHOLDER"
    input.facts.transition_plan_score < min_transition_plan_score
}

# Rule HP-007: Support Lobbying / AI Governance Transparency Proposals
triggered_rules contains "HP-007_TRANSPARENCY_PROPOSAL_SUPPORT" if {
    input.resolution.category in {"POLITICAL_LOBBYING", "HUMAN_CAPITAL_AI"}
    input.resolution.proponent == "SHAREHOLDER"
    input.facts.disclosure_gap == true
}

default recommendation := "AGAINST"

recommendation := "FOR" if {
    input.resolution.proponent == "MANAGEMENT"
    count(triggered_rules) == 0
}

recommendation := "AGAINST" if {
    input.resolution.proponent == "MANAGEMENT"
    count(triggered_rules) > 0
}

recommendation := "FOR" if {
    input.resolution.proponent == "SHAREHOLDER"
    count(triggered_rules) > 0
}

recommendation := "AGAINST" if {
    input.resolution.proponent == "SHAREHOLDER"
    count(triggered_rules) == 0
}

# Override authorization contract (Recommendation-Only — no external vote execution)
allow_override_request if {
    input.actor.role in {"PM", "ANALYST", "HEAD_OF_STEWARDSHIP"}
    input.hours_until_deadline >= 48
    count(trim_space(input.rationale)) >= 50
    count(input.cited_chunk_ids) >= 1
}
