"""Executable Bespoke House Stewardship Policy Engine (Recommendation Only).

Supports custom per-mandate policy thresholds (ProxyBeacon bespoke policy model),
optional live OPA HTTP evaluation (`settings.opa_url`), and 100% parity deterministic
Python fallback matching `policies/house_stewardship_policy.rego`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import httpx

from stewardos.core.types import ResolutionCategory, VoteDirection
from stewardos.platform.config import settings


@dataclass(frozen=True)
class PolicyThresholds:
    max_director_boards: int = 4
    max_ceo_boards: int = 2
    min_board_independence_pct: float = 50.0
    min_stalled_days: int = 180
    max_ceo_pay_ratio: float = 2.5
    min_prior_sop_pct: float = 70.0
    max_auditor_tenure_years: int = 20
    max_non_audit_fee_pct: float = 50.0
    min_transition_plan_score: float = 50.0


@dataclass(frozen=True)
class PolicyInput:
    category: ResolutionCategory
    proponent: str  # "MANAGEMENT" | "SHAREHOLDER"
    facts: dict[str, float | bool | str]
    stalled_engagement_days: int = 0
    engagement_escalation_triggered: bool = False
    thresholds: PolicyThresholds = PolicyThresholds()


@dataclass(frozen=True)
class PolicyDecision:
    recommended_direction: VoteDirection
    triggered_rule_ids: tuple[str, ...]
    policy_version: str
    explanation: str
    engine_used: str = "PYTHON_DETERMINISTIC"


def _eval_director(inp: PolicyInput) -> tuple[list[str], list[str]]:
    rules, reasons = [], []
    f, t = inp.facts, inp.thresholds
    boards = float(f.get("director_public_boards", 0) or 0)
    if boards > t.max_director_boards:
        rules.append("HP-001_DIRECTOR_OVERBOARDING")
        reasons.append(f"Nominee sits on {int(boards)} public boards (> {t.max_director_boards} limit).")
    if f.get("is_ceo_director") is True and boards > t.max_ceo_boards:
        rules.append("HP-001_CEO_OVERBOARDING")
        reasons.append(f"Active CEO sits on {int(boards)} public boards (> {t.max_ceo_boards} CEO limit).")
    indep = f.get("board_independence_pct")
    if indep is not None and float(indep) < t.min_board_independence_pct:
        rules.append("HP-002_BOARD_INDEPENDENCE")
        reasons.append(
            f"Board independence is {float(indep):.1f}% (< {t.min_board_independence_pct:.0f}% threshold)."
        )
    if inp.engagement_escalation_triggered and inp.stalled_engagement_days >= t.min_stalled_days:
        rules.append("HP-003_STALLED_ENGAGEMENT_ESCALATION")
        reasons.append(
            f"Active engagement stalled for {inp.stalled_engagement_days} days with escalation triggered."
        )
    return rules, reasons


def _eval_say_on_pay(inp: PolicyInput) -> tuple[list[str], list[str]]:
    rules, reasons = [], []
    f, t = inp.facts, inp.thresholds
    pay_ratio = float(f.get("ceo_pay_vs_peer_ratio", 0) or 0)
    if pay_ratio > t.max_ceo_pay_ratio:
        rules.append("HP-004_SAY_ON_PAY_EXCESSIVE")
        reasons.append(f"CEO pay is {pay_ratio:.2f}x peer median (> {t.max_ceo_pay_ratio:.1f}x limit).")
    prior_support = f.get("prior_say_on_pay_support_pct")
    if prior_support is not None and float(prior_support) < t.min_prior_sop_pct:
        rules.append("HP-004_SAY_ON_PAY_LOW_PRIOR_SUPPORT")
        reasons.append(
            f"Prior Say-on-Pay support was {float(prior_support):.1f}% (< {t.min_prior_sop_pct:.0f}% threshold)."
        )
    return rules, reasons


def _eval_other_categories(inp: PolicyInput) -> tuple[list[str], list[str]]:
    f, t = inp.facts, inp.thresholds
    if inp.category == ResolutionCategory.AUDITOR_RATIFICATION:
        tenure = float(f.get("auditor_tenure_years", 0) or 0)
        non_audit = float(f.get("non_audit_fee_pct", 0) or 0)
        if tenure > t.max_auditor_tenure_years and non_audit > t.max_non_audit_fee_pct:
            return (
                ["HP-005_AUDITOR_INDEPENDENCE"],
                [
                    f"Auditor tenure {int(tenure)} yrs (>{t.max_auditor_tenure_years}) "
                    f"and non-audit fees {non_audit:.1f}% (>{t.max_non_audit_fee_pct:.0f}%)."
                ],
            )
    elif inp.category == ResolutionCategory.CLIMATE_TRANSITION and inp.proponent == "SHAREHOLDER":
        tp_score = f.get("transition_plan_score")
        if tp_score is not None and float(tp_score) < t.min_transition_plan_score:
            return (
                ["HP-006_CLIMATE_PROPOSAL_SUPPORT"],
                [
                    f"Transition plan score is {float(tp_score):.1f}/100 "
                    f"(< {t.min_transition_plan_score:.0f}); support shareholder climate proposal."
                ],
            )
    elif (
        inp.category in {ResolutionCategory.POLITICAL_LOBBYING, ResolutionCategory.HUMAN_CAPITAL_AI}
        and inp.proponent == "SHAREHOLDER"
        and f.get("disclosure_gap") is True
    ):
        return (
            ["HP-007_TRANSPARENCY_PROPOSAL_SUPPORT"],
            ["Material disclosure gap identified; support transparency proposal."],
        )
    return [], []


def _try_live_opa(inp: PolicyInput) -> PolicyDecision | None:
    if not settings.opa_url:
        return None
    url = f"{settings.opa_url.rstrip('/')}/house_policy"
    opa_payload = {
        "input": {
            "resolution": {"category": inp.category.value, "proponent": inp.proponent},
            "facts": inp.facts,
            "engagement": {
                "stalled_days": inp.stalled_engagement_days,
                "escalation_triggered": inp.engagement_escalation_triggered,
            },
            "thresholds": asdict(inp.thresholds),
        }
    }
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.post(url, json=opa_payload)
            if resp.status_code != 200:
                return None
            result = resp.json().get("result", {})
            rec_str = result.get("recommendation")
            rules = sorted(result.get("triggered_rules", []))
            if rec_str not in {d.value for d in VoteDirection}:
                return None
            return PolicyDecision(
                recommended_direction=VoteDirection(rec_str),
                triggered_rule_ids=tuple(rules),
                policy_version=settings.policy_version,
                explanation=(
                    f"OPA evaluated rules: {', '.join(rules)}."
                    if rules
                    else "OPA evaluated: no House Stewardship Policy exceptions triggered."
                ),
                engine_used="OPA_LIVE",
            )
    except httpx.HTTPError:
        return None


def evaluate_house_policy(inp: PolicyInput) -> PolicyDecision:
    """Deterministic evaluation of House Stewardship Policy rules HP-001 through HP-007."""
    opa_decision = _try_live_opa(inp)
    if opa_decision is not None:
        return opa_decision

    if inp.category == ResolutionCategory.DIRECTOR_ELECTION:
        rules, reasons = _eval_director(inp)
    elif inp.category == ResolutionCategory.SAY_ON_PAY:
        rules, reasons = _eval_say_on_pay(inp)
    else:
        rules, reasons = _eval_other_categories(inp)

    if inp.proponent == "MANAGEMENT":
        direction = VoteDirection.AGAINST if rules else VoteDirection.FOR
        if not reasons:
            reasons.append("No House Stewardship Policy exceptions triggered; support management.")
    elif inp.proponent == "SHAREHOLDER":
        direction = VoteDirection.FOR if rules else VoteDirection.AGAINST
        if not reasons:
            reasons.append("No material gap identified under House Policy; do not support.")
    else:
        direction = VoteDirection.AGAINST
        reasons.append(f"Unknown proponent '{inp.proponent}'; fail-safe AGAINST.")

    return PolicyDecision(
        recommended_direction=direction,
        triggered_rule_ids=tuple(rules),
        policy_version=settings.policy_version,
        explanation=" ".join(reasons),
        engine_used="PYTHON_DETERMINISTIC",
    )
