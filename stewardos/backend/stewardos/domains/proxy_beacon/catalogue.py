"""46-Rule House Policy Catalogue, VoteForge Live Guideline Check, and YAML Policy DSL."""

from __future__ import annotations

import re

# Complete 46-rule DWS-2026-aligned House Stewardship Policy Catalogue
HOUSE_POLICY_CATALOGUE_46: list[dict[str, str]] = [
    # Board (10)
    {"issue_id": "board.independence", "theme": "Board", "vote_target": "Nomination Committee Chair", "action": "AGAINST", "thresholds": "Min Independent (%): 50 · Controlled Co Min (%): 33", "rationale": "A board needs an independent majority to oversee management."},
    {"issue_id": "board.committee_independence", "theme": "Board", "vote_target": "Non-Independent Committee Members", "action": "AGAINST", "thresholds": "Audit Min (%): 100 · Rem/Nom Min (%): 50", "rationale": "Audit committee must be fully independent; Rem/Nom majority independent."},
    {"issue_id": "board.chair_ceo_separation", "theme": "Board", "vote_target": "Combined Chair/CEO", "action": "AGAINST", "thresholds": "Accept Lead Independent Director: true · Oppose Former CEO as Chair: true", "rationale": "Combined Chair/CEO requires a strong Lead Independent Director."},
    {"issue_id": "board.overboarding", "theme": "Board", "vote_target": "Overboarded Director", "action": "AGAINST", "thresholds": "Max Non-Exec Mandates: 4 · Max CEO Mandates: 2 · Chair Counts As: 2", "rationale": "Directors need sufficient bandwidth for effective board oversight."},
    {"issue_id": "board.attendance", "theme": "Board", "vote_target": "Low Attendance Director", "action": "AGAINST", "thresholds": "Min Attendance (%): 75", "rationale": "Attendance below 75% without explanation indicates weak commitment."},
    {"issue_id": "board.tenure_refreshment", "theme": "Board", "vote_target": "Nomination Committee Chair", "action": "AGAINST", "thresholds": "Max Independence Tenure: 12 yrs · Max Avg Tenure: 10 yrs", "rationale": "Excessive tenure erodes independence and signals lack of refreshment."},
    {"issue_id": "board.election_practices", "theme": "Board", "vote_target": "Governance Committee Chair", "action": "AGAINST", "thresholds": "Require Annual Election: true · Oppose Bundled Slates: true", "rationale": "Shareholders should elect directors individually each year."},
    {"issue_id": "board.size_limits", "theme": "Board", "vote_target": "Nomination Committee Chair", "action": "AGAINST", "thresholds": "Min Size: 5 · Max Size: 16", "rationale": "Overly small or bloated boards impair decision-making."},
    {"issue_id": "board.contested_election", "theme": "Board", "vote_target": "Contested Slate", "action": "REFER", "thresholds": "Universal Proxy Card Contested: true", "rationale": "Contested director elections require analyst HITL review."},
    {"issue_id": "board.risk_oversight", "theme": "Board", "vote_target": "Audit/Risk Committee Chair", "action": "AGAINST", "thresholds": "Material Risk Control Failure: true", "rationale": "Material internal control or compliance failures trigger accountability."},
    # Diversity (4)
    {"issue_id": "diversity.gender_board", "theme": "Diversity", "vote_target": "Nomination Committee Chair", "action": "AGAINST", "thresholds": "Min Underrepresented Gender (%): 30 · EU Min (%): 40", "rationale": "Diverse boards make better long-term governance decisions."},
    {"issue_id": "diversity.ethnic_disclosure", "theme": "Diversity", "vote_target": "Nomination Committee Chair", "action": "AGAINST", "thresholds": "Large-Cap Ethnic Diversity Disclosure Required: true", "rationale": "Large-cap boards should disclose racial/ethnic composition."},
    {"issue_id": "diversity.exec_pipeline", "theme": "Diversity", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "EEO-1 / Pay Gap Disclosure Missing: true", "rationale": "Support transparent workforce diversity reporting."},
    {"issue_id": "diversity.pay_equity", "theme": "Diversity", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Gender/Racial Pay Gap Audit Missing: true", "rationale": "Pay equity audits mitigate human-capital retention risk."},
    # Remuneration (8)
    {"issue_id": "remuneration.say_on_pay_ratio", "theme": "Remuneration", "vote_target": "Say-on-Pay", "action": "AGAINST", "thresholds": "Max CEO Pay vs Peer Median: 2.5x", "rationale": "Excessive executive pay disconnected from peer benchmarks erodes value."},
    {"issue_id": "remuneration.prior_dissent", "theme": "Remuneration", "vote_target": "Say-on-Pay / Rem Chair", "action": "AGAINST", "thresholds": "Min Prior Support (%): 70", "rationale": "Low prior support without responsive changes warrants opposition."},
    {"issue_id": "remuneration.ltip_horizon", "theme": "Remuneration", "vote_target": "Equity Incentive Plan", "action": "AGAINST", "thresholds": "Min Performance Vesting Period: 3 yrs", "rationale": "Long-term incentives must align with multi-year value creation."},
    {"issue_id": "remuneration.esg_kpis", "theme": "Remuneration", "vote_target": "Remuneration Policy", "action": "AGAINST", "thresholds": "High-Emitter Climate KPI Weight Min (%): 10", "rationale": "High-emitting issuers should link executive pay to transition KPIs."},
    {"issue_id": "remuneration.severance_cap", "theme": "Remuneration", "vote_target": "Golden Parachute", "action": "AGAINST", "thresholds": "Max Severance Multiple: 2.0x · Single-Trigger Prohibited: true", "rationale": "Excessive golden parachutes misalign M&A incentives."},
    {"issue_id": "remuneration.clawback", "theme": "Remuneration", "vote_target": "Remuneration Policy", "action": "AGAINST", "thresholds": "Malus & Clawback Policy Required: true", "rationale": "Robust clawback provisions protect against restatements or misconduct."},
    {"issue_id": "remuneration.equity_dilution", "theme": "Remuneration", "vote_target": "Equity Plan", "action": "AGAINST", "thresholds": "Max Total Dilution (%): 10.0 · Max Burn Rate (%): 2.0", "rationale": "Excessive equity plan dilution transfers wealth from shareholders."},
    {"issue_id": "remuneration.one_off_grants", "theme": "Remuneration", "vote_target": "Say-on-Pay", "action": "AGAINST", "thresholds": "Unjustified Retention/One-Off Grant: true", "rationale": "Discretionary one-off grants undermine pay-for-performance."},
    # Audit (4)
    {"issue_id": "audit.non_audit_fees", "theme": "Audit", "vote_target": "Auditor Ratification", "action": "AGAINST", "thresholds": "Max Non-Audit Fee Share (%): 50 · Tenure > 20 yrs", "rationale": "High non-audit fees compromise external auditor independence."},
    {"issue_id": "audit.tenure_rotation", "theme": "Audit", "vote_target": "Audit Committee Chair", "action": "AGAINST", "thresholds": "EU Mandatory Rotation > 20 yrs · US Review > 25 yrs", "rationale": "Mandatory audit firm tendering preserves skepticism."},
    {"issue_id": "audit.climate_accounting", "theme": "Audit", "vote_target": "Financial Statements / Audit Chair", "action": "AGAINST", "thresholds": "Material Climate Assumptions Missing from Notes: true", "rationale": "High-emitting issuers must reflect transition assumptions in audited accounts."},
    {"issue_id": "audit.restatement_controls", "theme": "Audit", "vote_target": "Audit Committee Chair", "action": "AGAINST", "thresholds": "Unremediated Material Weakness > 2 yrs: true", "rationale": "Persistent internal control weaknesses require board accountability."},
    # Capital (4)
    {"issue_id": "capital.share_issuance", "theme": "Capital", "vote_target": "General Share Issuance", "action": "AGAINST", "thresholds": "Max Issuance Without Pre-Emption (%): 10", "rationale": "Protects existing shareholders from excessive dilutive issuance."},
    {"issue_id": "capital.buybacks", "theme": "Capital", "vote_target": "Share Repurchase Authority", "action": "FOR", "thresholds": "Max Repurchase (%): 10 · Transparent Price Cap: true", "rationale": "Standard repurchase authorities are supported within market caps."},
    {"issue_id": "capital.dual_class", "theme": "Capital", "vote_target": "Governance Chair / Charter", "action": "AGAINST", "thresholds": "Unequal Voting Rights Without 7-Yr Sunset: true", "rationale": "One-share-one-vote is foundational to shareholder accountability."},
    {"issue_id": "capital.ma_transactions", "theme": "Capital", "vote_target": "Merger / Acquisition", "action": "REFER", "thresholds": "Strategic M&A Review Required: true", "rationale": "Major M&A transactions require case-by-case PM & Stewardship review."},
    # Climate (5)
    {"issue_id": "climate.director_accountability", "theme": "Climate", "vote_target": "Board Chair / Sustainability Chair", "action": "AGAINST", "thresholds": "Focus List Issuer + Stalled Engagement >= 180d", "rationale": "Escalates stalled climate engagements to Board Chair accountability."},
    {"issue_id": "climate.transition_plan", "theme": "Climate", "vote_target": "Shareholder Climate Proposal", "action": "FOR", "thresholds": "Transition Plan Score < 50/100", "rationale": "Supports credible net-zero transition capex proposals when gaps exist."},
    {"issue_id": "climate.scope3_disclosure", "theme": "Climate", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Material Scope 3 Undisclosed: true", "rationale": "Value-chain emissions disclosure is essential for systemic risk."},
    {"issue_id": "climate.say_on_climate_mgmt", "theme": "Climate", "vote_target": "Management Say-on-Climate", "action": "AGAINST", "thresholds": "Not Paris-Aligned / Missing 2030 Target: true", "rationale": "Management climate plans must include credible medium-term targets."},
    {"issue_id": "climate.methane_flaring", "theme": "Climate", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "OGMP 2.0 Methane Reporting Missing: true", "rationale": "Methane abatement is the highest-impact near-term energy lever."},
    # Nature (3)
    {"issue_id": "nature.deforestation", "theme": "Nature", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Zero-Deforestation Supply Chain Policy Missing: true", "rationale": "Deforestation-exposed value chains face EU EUDR & reputational risk."},
    {"issue_id": "nature.water_risk", "theme": "Nature", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "High Water-Stress Operations Unreported: true", "rationale": "Water scarcity creates direct operational continuity risk."},
    {"issue_id": "nature.tnfd_disclosure", "theme": "Nature", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "High Nature Dependency + No TNFD Alignment: true", "rationale": "Encourages structured biodiversity risk disclosure."},
    # Social (4)
    {"issue_id": "social.human_rights_dd", "theme": "Social", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "UNGP Human Rights Due Diligence Missing: true", "rationale": "Supply-chain human rights diligence mitigates legal and operational risk."},
    {"issue_id": "social.ai_governance", "theme": "Social", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Material AI Safety / Ethics Disclosure Gap: true", "rationale": "AI governance oversight protects against regulatory and liability risk."},
    {"issue_id": "social.health_safety", "theme": "Social", "vote_target": "Safety / Ops Committee Chair", "action": "AGAINST", "thresholds": "Recurring Fatalities Without Remediation: true", "rationale": "Severe workplace safety failures warrant board accountability."},
    {"issue_id": "social.freedom_of_association", "theme": "Social", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Independent Labor Rights Assessment Requested: true", "rationale": "Supports transparent labor practices in high-risk operations."},
    # Governance (4)
    {"issue_id": "governance.political_lobbying", "theme": "Governance", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Trade Association Climate Alignment Gap: true", "rationale": "Lobbying must align with stated corporate climate commitments."},
    {"issue_id": "governance.special_meetings", "theme": "Governance", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "Threshold <= 15% Shareholding", "rationale": "Shareholders need a reasonable right to call special meetings."},
    {"issue_id": "governance.proxy_access", "theme": "Governance", "vote_target": "Shareholder Proposal", "action": "FOR", "thresholds": "3% for 3 Years Standard", "rationale": "Proxy access strengthens long-term shareholder board oversight."},
    {"issue_id": "governance.virtual_agm", "theme": "Governance", "vote_target": "Charter Amendment", "action": "AGAINST", "thresholds": "Virtual-Only AGM Without Shareholder Q&A Rights: true", "rationale": "Hybrid meetings are preferred; shareholder participation must be preserved."},
]

DEFAULT_POLICY_DSL_YAML = """policy_id: stewardos-house-2026
version: "2026.1"
market: US_EU_GLOBAL
description: "Deterministic House Stewardship Voting Policy (Recommendation Only)"

thresholds:
  max_director_boards: 4
  max_ceo_boards: 2
  min_board_independence_pct: 50.0
  min_stalled_days: 180
  max_ceo_pay_ratio: 2.5
  min_prior_sop_pct: 70.0
  max_auditor_tenure_years: 20
  max_non_audit_fee_pct: 50.0
  min_transition_plan_score: 50.0
"""


def draft_yaml_from_plain_english(instruction: str) -> str:
    """Deterministically translate plain-English policy rule edits into YAML DSL."""
    text = instruction.lower()
    t = {
        "max_director_boards": 4,
        "max_ceo_boards": 2,
        "min_board_independence_pct": 50.0,
        "min_stalled_days": 180,
        "max_ceo_pay_ratio": 2.5,
        "min_prior_sop_pct": 70.0,
        "max_auditor_tenure_years": 20,
        "max_non_audit_fee_pct": 50.0,
        "min_transition_plan_score": 50.0,
    }
    patterns = [
        ("max_auditor_tenure_years", r"auditor\s+tenure.*?(\d+)"),
        ("max_non_audit_fee_pct", r"non[- ]audit.*?(\d+(?:\.\d+)?)"),
        ("max_director_boards", r"(?:director|public)\s+boards?.*?(\d+)"),
        ("min_board_independence_pct", r"independence.*?(\d+(?:\.\d+)?)"),
        ("max_ceo_pay_ratio", r"(?:ceo\s+)?pay.*?(\d+(?:\.\d+)?)"),
        ("min_transition_plan_score", r"transition.*?(\d+(?:\.\d+)?)"),
    ]
    for key, pat in patterns:
        m = re.search(pat, text)
        if m:
            val = float(m.group(1))
            t[key] = int(val) if isinstance(t[key], int) else val

    return (
        f"policy_id: stewardos-custom-draft\n"
        f'version: "2026.2-draft"\n'
        f"market: US_EU_GLOBAL\n"
        f'description: "Drafted from: {instruction.strip()[:100]}"\n\n'
        f"thresholds:\n"
        + "\n".join(f"  {k}: {v}" for k, v in t.items())
        + "\n"
    )


def parse_thresholds_from_yaml(yaml_text: str) -> dict[str, float | int]:
    """Extract numeric threshold keys from Policy DSL YAML without external PyYAML dependency."""
    out: dict[str, float | int] = {}
    int_keys = {"max_director_boards", "max_ceo_boards", "min_stalled_days", "max_auditor_tenure_years"}
    for line in yaml_text.splitlines():
        m = re.match(r"^\s*([a-z_]+)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*$", line)
        if not m:
            continue
        k, v = m.group(1), float(m.group(2))
        out[k] = int(v) if k in int_keys else v
    return out
