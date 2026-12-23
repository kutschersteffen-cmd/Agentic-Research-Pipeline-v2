"""Public Disclosure Language Guard for stewardship, voting, RFP, and presentation outputs.

Deterministic, zero-LLM regex/phrase scanner with two severities:
- BLOCK: acting in concert / coordinated voting, sole or post-hoc implied causality
  (including "following our engagement"), MNPI / confidential board feedback, and
  group-independence / self-voting conflicts.
- WARN: guarantees & absolutes, activist / non-financial framing, unsubstantiated
  impact superlatives, and management-instruction phrasing.

Pure stdlib (zero internal dependencies) so any ARP package can import it cleanly.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

Severity = Literal["BLOCK", "WARN"]


@dataclass(frozen=True)
class DisclosureFinding:
    rule_id: str
    category: str
    severity: Severity
    matched_text: str
    reason: str
    suggestion: str

    def to_dict(self) -> dict[str, str]:
        return {
            "rule_id": self.rule_id,
            "category": self.category,
            "severity": self.severity,
            "matched_text": self.matched_text,
            "reason": self.reason,
            "suggestion": self.suggestion,
        }


@dataclass(frozen=True)
class DisclosureScanResult:
    findings: tuple[DisclosureFinding, ...] = ()

    @property
    def blocked(self) -> tuple[DisclosureFinding, ...]:
        return tuple(f for f in self.findings if f.severity == "BLOCK")

    @property
    def warnings(self) -> tuple[DisclosureFinding, ...]:
        return tuple(f for f in self.findings if f.severity == "WARN")

    @property
    def has_block(self) -> bool:
        return any(f.severity == "BLOCK" for f in self.findings)

    @property
    def has_warn(self) -> bool:
        return any(f.severity == "WARN" for f in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_block": self.has_block,
            "has_warn": self.has_warn,
            "block_count": len(self.blocked),
            "warn_count": len(self.warnings),
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass(frozen=True)
class _Rule:
    rule_id: str
    category: str
    severity: Severity
    pattern: re.Pattern[str]
    reason: str
    suggestion: str


def _rx(expr: str) -> re.Pattern[str]:
    return re.compile(expr, re.IGNORECASE)


_RULES: tuple[_Rule, ...] = (
    # --- BLOCK rules ---
    _Rule(
        rule_id="acting_in_concert",
        category="Acting in Concert / Antitrust",
        severity="BLOCK",
        pattern=_rx(
            r"\b("
            r"acting\s+in\s+concert|"
            r"coordinated\s+(?:our\s+)?(?:vot(?:e|es|ing)|engagement|campaign|escalation)|"
            r"coordinat(?:ed|ing)\s+with\s+other\s+(?:investors|shareholders|asset\s+managers)|"
            r"joint(?:ly)?\s+(?:vot(?:ed|ing)|escalat(?:ed|ing|ion)|campaign)|"
            r"pool(?:ed|ing)\s+(?:our\s+)?voting\s+rights|"
            r"shared\s+voting\s+instruction|"
            r"agreed\s+with\s+other\s+(?:investors|shareholders)\s+to\s+vote|"
            r"gemeinsames\s+Handeln|"
            r"abgestimmtes\s+Verhalten|"
            r"gemeinsame\s+Stimmrechtsausübung"
            r")\b"
        ),
        reason="Implies coordinated voting or acting in concert (§ 34 WpHG / § 30 WpÜG / US Antitrust risk).",
        suggestion="State independent decision-making: 'We participated in industry dialogue and reached our voting and engagement decisions independently.'",
    ),
    _Rule(
        rule_id="sole_or_implied_causality",
        category="Sole / Implied Causality",
        severity="BLOCK",
        pattern=_rx(
            r"\b("
            r"following\s+our\s+(?:engagement|dialogue|meeting|letter|escalation|vote)|"
            r"after\s+we\s+(?:engaged|met\s+with|wrote\s+to|voted\s+against)|"
            r"subsequent\s+to\s+our\s+(?:engagement|dialogue|meeting|escalation)|"
            r"in\s+response\s+to\s+our\s+(?:engagement|dialogue|vote|letter|escalation)|"
            r"as\s+a\s+result\s+of\s+our\s+(?:engagement|dialogue|vote|stewardship|escalation)|"
            r"because\s+we\s+(?:engaged|voted\s+against|escalated)|"
            r"our\s+(?:engagement|dialogue|vote|stewardship)\s+(?:led\s+to|resulted\s+in|caused|drove|forced|secured|achieved|delivered)\b|"
            r"we\s+(?:forced|compelled|convinced|persuaded|caused|pushed|got)\s+(?:the\s+)?(?:company|issuer|board|management)\s+to\b|"
            r"infolge\s+unseres\s+Engagements|"
            r"durch\s+unser\s+Engagement\s+(?:erreicht|bewirkt|erzwungen)|"
            r"wir\s+haben\s+(?:das\s+Unternehmen|den\s+Vorstand)\s+(?:gezwungen|dazu\s+gebracht)"
            r")\b"
        ),
        reason="Asserts sole or post-hoc implied causality between stewardship activity and a corporate decision (greenwashing / attribution risk).",
        suggestion="Separate our activity from the company's independent public action: 'We raised [topic] during our [period] engagement. Separately, in [period] the company publicly announced [change].'",
    ),
    _Rule(
        rule_id="mnpi_or_confidential",
        category="MNPI / Confidential Information",
        severity="BLOCK",
        pattern=_rx(
            r"\b("
            r"off[\s-]the[\s-]record|"
            r"(?:privately|confidentially)\s+(?:told|informed|confirmed|shared\s+with|committed\s+to)\s+us|"
            r"confidential\s+(?:board|management|meeting)\s+(?:feedback|commitment|information|details|plan)|"
            r"ahead\s+of\s+(?:the\s+)?(?:public\s+)?announcement|"
            r"before\s+(?:it\s+was|the\s+company)\s+publicly\s+announced|"
            r"non[\s-]public\s+(?:commitment|information|plan|guidance|disclosure)|"
            r"material\s+non[\s-]public|"
            r"inside\s+information"
            r")\b"
        ),
        reason="References confidential dialogue, off-the-record feedback, or potential MNPI unsuitable for external disclosure.",
        suggestion="Cite only publicly disclosed company statements or aggregate, non-attributed thematic progress.",
    ),
    _Rule(
        rule_id="group_independence_conflict",
        category="Group Independence / Conflict of Interest",
        severity="BLOCK",
        pattern=_rx(
            r"\b("
            r"voted\s+in\s+line\s+with\s+our\s+parent|"
            r"aligned\s+(?:our\s+vote|voting)\s+with\s+our\s+parent|"
            r"supported\s+our\s+parent\s+(?:bank|company|group)|"
            r"voted\s+on\s+(?:our\s+)?parent(?:'s)?\s+shares"
            r")\b"
        ),
        reason="Conflicts with voting independence and conflict-of-interest walls.",
        suggestion="State that the firm exercises voting rights independently under its Corporate Governance & Proxy Voting Policy and conflict-of-interest controls.",
    ),
    # --- WARN rules ---
    _Rule(
        rule_id="guarantee_or_absolute",
        category="Guarantees & Absolutes",
        severity="WARN",
        pattern=_rx(
            r"\b("
            r"guarantees?|guaranteed|"
            r"100%\s+(?:ESG|sustainable|compliant|aligned)|"
            r"zero\s+(?:controversy|controversies|carbon|emissions\s+risk)|"
            r"always\s+votes?\s+(?:against|for)|"
            r"never\s+invests?\s+in|"
            r"ensures?\s+(?:that\s+)?(?:all|every|full|100%|zero|outperformance|returns|compliance)|"
            r"risk[\s-]free|"
            r"garantiert(?:e|en)?|"
            r"stimmt\s+immer\s+(?:gegen|für)"
            r")\b"
        ),
        reason="Absolute or guarantee phrasing creates legal/regulatory misrepresentation risk.",
        suggestion="Use qualified, policy-anchored language: 'under our policy we generally expect / typically vote against, subject to case-by-case assessment.'",
    ),
    _Rule(
        rule_id="activist_or_non_financial",
        category="Activist / Non-Financial Framing",
        severity="WARN",
        pattern=_rx(
            r"\b("
            r"save\s+the\s+planet|"
            r"activist\s+(?:investor|campaign|stance)|"
            r"boycott(?:ing|ed)?|"
            r"punish(?:ing|ed)?\s+(?:the\s+)?(?:company|issuer|board|management)|"
            r"moral\s+(?:imperative|obligation|duty)|"
            r"political\s+agenda"
            r")\b"
        ),
        reason="Non-financial or activist framing conflicts with fiduciary duty and financial materiality standards.",
        suggestion="Frame stewardship in terms of long-term financial value, governance risk management, and fiduciary duty to clients.",
    ),
    _Rule(
        rule_id="impact_superlative",
        category="Unsubstantiated Impact / Superlatives",
        severity="WARN",
        pattern=_rx(
            r"\b("
            r"(?:proven|measurable)\s+real[\s-]world\s+impact|"
            r"real[\s-]world\s+impact|"
            r"best[\s-]in[\s-]class\s+(?:stewardship|governance|esg)|"
            r"industry[\s-]leading\s+(?:stewardship|voting|engagement)|"
            r"carbon[\s-]neutral\s+portfolio|"
            r"proven\s+impact"
            r")\b"
        ),
        reason="Unsubstantiated impact or superlative claim triggers ESMA / BaFin / SEC anti-greenwashing scrutiny.",
        suggestion="Report verifiable activity metrics (meetings held, votes cast, milestones tracked) without unverified impact superlatives.",
    ),
    _Rule(
        rule_id="management_instruction",
        category="Management Instruction / Micromanagement",
        severity="WARN",
        pattern=_rx(
            r"\b("
            r"we\s+(?:instructed|directed|ordered|demanded\s+that)\s+(?:the\s+)?(?:company|issuer|board|management|CEO|CFO)|"
            r"we\s+told\s+(?:the\s+)?(?:CEO|CFO|board|management)\s+to\b"
            r")\b"
        ),
        reason="Implies directing day-to-day corporate management rather than exercising minority shareholder stewardship.",
        suggestion="Use 'we communicated our expectations regarding...' or 'we shared our governance perspective on...'.",
    ),
)

PROMPT_GUARD_RULES = (
    "PUBLIC DISCLOSURE LANGUAGE RULES (STRICT): "
    "Never imply acting in concert or coordinated voting; never claim sole or post-hoc causality "
    "(never write 'following our engagement', 'after we engaged', 'as a result of our engagement', or 'we forced/convinced'); "
    "state our stewardship activity and any independent public company announcement separately; "
    "never include confidential/off-the-record feedback or MNPI; "
    "avoid guarantees/absolutes ('guarantees', 'always votes against', '100% ESG-compliant'), "
    "activist framing, management-instruction phrasing, or unsubstantiated impact superlatives."
)


def scan_disclosure_text(text: str) -> DisclosureScanResult:
    """Scan a single text string for prohibited or red-flag public-disclosure wording."""
    if not text or not text.strip():
        return DisclosureScanResult()
    findings: list[DisclosureFinding] = []
    seen: set[tuple[str, str]] = set()
    for rule in _RULES:
        for match in rule.pattern.finditer(text):
            matched = " ".join(match.group(0).split())
            key = (rule.rule_id, matched.casefold())
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                DisclosureFinding(
                    rule_id=rule.rule_id,
                    category=rule.category,
                    severity=rule.severity,
                    matched_text=matched,
                    reason=rule.reason,
                    suggestion=rule.suggestion,
                )
            )
    findings.sort(key=lambda f: (0 if f.severity == "BLOCK" else 1, f.rule_id))
    return DisclosureScanResult(findings=tuple(findings))


def scan_texts(texts: Iterable[str]) -> DisclosureScanResult:
    """Scan multiple text fragments and return deduplicated findings (BLOCK first)."""
    combined: list[DisclosureFinding] = []
    seen: set[tuple[str, str]] = set()
    for text in texts:
        for finding in scan_disclosure_text(text).findings:
            key = (finding.rule_id, finding.matched_text.casefold())
            if key not in seen:
                seen.add(key)
                combined.append(finding)
    combined.sort(key=lambda f: (0 if f.severity == "BLOCK" else 1, f.rule_id))
    return DisclosureScanResult(findings=tuple(combined))


def _collect_row_strings(rows: list[Any], out: list[str]) -> None:
    for item in rows[:100]:
        if isinstance(item, dict):
            out.extend(cell for cell in item.values() if isinstance(cell, str) and cell.strip())


def _collect_result_strings(result: Any, out: list[str]) -> None:
    if isinstance(result, str):
        if result.strip():
            out.append(result)
    elif isinstance(result, list):
        _collect_row_strings(result, out)
    elif isinstance(result, dict):
        answer = result.get("answer_text")
        if isinstance(answer, str) and answer.strip():
            out.append(answer)
        for val in result.values():
            if isinstance(val, list):
                _collect_row_strings(val, out)


def extract_turn_texts(payload: dict[str, Any]) -> list[str]:
    """Collect all user-facing narrative and tabular text from an AgentTurn export payload."""
    texts: list[str] = []
    narrative = payload.get("narrative")
    if isinstance(narrative, str) and narrative.strip():
        texts.append(narrative)
    _collect_result_strings(payload.get("result"), texts)
    for read in payload.get("earlier_reads") or []:
        _collect_result_strings(read.get("result"), texts)
    return texts
