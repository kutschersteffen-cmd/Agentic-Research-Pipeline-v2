"""4-Role Document Critic & Cold-Reader Blind-Test for ARP v2 deliverables.

Combines deterministic Prose-CI (`prose_lint`), public-disclosure compliance scanning
(`disclosure_guard`), and cold-reader completeness checks to produce a structured
`CritiqueReport` plus an actionable Red-Team refinement prompt (no ungrounded claims).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from arp.agent import output_formats, prose_lint
from arp.compliance.disclosure_guard import scan_disclosure_text

_COMPANY_HINT_RE = re.compile(r"\b(?:inc\.|corp\.|ag|se|plc|ltd\.|group|holdings|platforms)\b", re.IGNORECASE)
_TABLE_OR_LIST_RE = re.compile(r"(?:^\|.+\|$|^[-*]\s+\*\*)", re.MULTILINE)


@dataclass(frozen=True)
class CritiqueReport:
    passed: bool
    format_id: str
    audience: str
    prose_report: dict[str, Any]
    disclosure_blocked: bool
    disclosure_findings: tuple[str, ...]
    blind_spots: tuple[str, ...]
    red_team_prompt: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _detect_blind_spots(
    text: str,
    *,
    companies: list[str] | None,
    has_scope_note: bool,
) -> list[str]:
    """Cold-reader blind-test heuristics: catch missing company breakdowns or missing scope/date grounding."""
    spots: list[str] = []
    low = text.casefold()
    if companies:
        missing = [c for c in companies if c.strip() and c.strip().casefold() not in low]
        if missing:
            spots.append(
                f"Granular per-company breakdown omits requested issuer(s): {', '.join(missing[:6])}."
            )
    elif len(text) > 260 and _COMPANY_HINT_RE.search(text) and not _TABLE_OR_LIST_RE.search(text):
        spots.append(
            "Multiple entities appear in running text without a scannable per-company list or table in section 3."
        )
    if len(text) > 220 and not has_scope_note and not re.search(r"\b(?:20\d{2}|scope|quelle|source|n-px|stewardiq|zeitraum)\b", low):
        spots.append("Cold-reader check: state reporting period and data source explicitly so the document stands alone.")
    return spots


def critique_draft(
    text: str,
    *,
    format_id: str = "executive_brief",
    lang: str = "auto",
    audience: str | None = None,
    companies: list[str] | None = None,
) -> CritiqueReport:
    """Run deterministic Red-Team + Cold-Reader + Prose-CI + Disclosure Guard checks on a draft."""
    spec = output_formats.FORMAT_MAP.get(format_id) or output_formats.FORMAT_MAP["executive_brief"]
    resolved_audience = audience or spec.disclosure_mode
    detected_lang = "German" if (lang == "auto" and prose_lint._detect_lang(text, "auto") == "de") else lang
    expected = spec.sections_de if detected_lang.casefold().startswith(("de", "ger")) else spec.sections_en

    prose = prose_lint.lint_prose(
        text,
        lang=detected_lang,
        expected_sections=expected,
        audience=resolved_audience,
    )
    disc = scan_disclosure_text(text)
    disc_notes = tuple(f"[{f.severity}] {f.matched_text} ({f.category}): {f.suggestion}" for f in disc.findings)
    spots = tuple(_detect_blind_spots(text, companies=companies, has_scope_note="scope" in text.casefold()))

    passed = prose.passed and not disc.has_block and not spots
    prompt = build_red_team_prompt(
        text,
        prose_repair=prose.repair_prompt,
        disclosure_notes=disc_notes,
        blind_spots=spots,
        audience=resolved_audience,
        lang=prose.language,
    )
    return CritiqueReport(
        passed=passed,
        format_id=spec.id,
        audience=resolved_audience,
        prose_report=prose.to_dict(),
        disclosure_blocked=disc.has_block,
        disclosure_findings=disc_notes,
        blind_spots=spots,
        red_team_prompt=prompt,
    )


def build_red_team_prompt(
    draft: str,
    *,
    prose_repair: str,
    disclosure_notes: tuple[str, ...],
    blind_spots: tuple[str, ...],
    audience: str,
    lang: str,
) -> str:
    """Build a focused 2nd-pass Red-Team & Reader Blind-Test revision prompt when issues exist."""
    issues: list[str] = []
    if disclosure_notes:
        issues.append("Disclosure Guard issues (MUST fix):\n" + "\n".join(f"- {n}" for n in disclosure_notes))
    if blind_spots:
        issues.append("Cold-reader blind spots:\n" + "\n".join(f"- {s}" for s in blind_spots))
    if prose_repair:
        issues.append(prose_repair)
    if not issues:
        return ""
    role = (
        "Act as a skeptical institutional client & compliance reviewer."
        if audience == "external"
        else "Act as a skeptical Investment Committee (IC) reviewer."
    )
    language_note = "Respond in German." if lang == "de" else "Respond in English."
    return (
        f"{role} {language_note} Revise the draft below using ONLY facts and numbers already present "
        "(never invent figures or rationales), preserving the 3-part Executive Summary structure:\n\n"
        + "\n\n".join(issues)
        + f"\n\nDraft:\n{draft}"
    )
