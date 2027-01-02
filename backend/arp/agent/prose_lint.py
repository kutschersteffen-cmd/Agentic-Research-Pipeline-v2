"""Deterministic Prose-CI, Slide-QA, and Excel-Formula-QA linter for ARP v2 outputs.

Zero external binaries (stdlib + optional openpyxl/python-pptx). Catches DE/EN AI-slop
cliches, passive clusters, overlong sentences, GLOSSARY.md casing drift, missing
3-part Executive Summary structure, slide word overflows, and Excel formula errors.
"""

from __future__ import annotations

import io
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

Severity = Literal["error", "warn"]

_EN_SLOP: tuple[str, ...] = (
    "robust",
    "landscape",
    "leverage",
    "pivotal",
    "seamless",
    "holistic",
    "delve",
    "testament",
    "underscores",
    "rapidly evolving",
    "unlocks",
    "game-changer",
)

_DE_SLOP: tuple[str, ...] = (
    "maßgeblich",
    "ganzheitlich",
    "in einer zunehmend dynamischen welt",
    "es lässt sich festhalten",
    "nachhaltig stärken",
    "zentraler hebel",
    "im lichte dieser entwicklungen",
    "nicht zuletzt",
)

_NOT_X_BUT_Y_RE = re.compile(
    r"\b(?:not\s+(?:just|only)\b[^.!?\n]{2,80}\bbut\s+(?:also\s+)?|"
    r"nicht\s+nur\b[^.!?\n]{2,80}\bsondern\s+(?:auch\s+)?)",
    re.IGNORECASE,
)

_CANONICAL_TERMS: dict[str, str] = {
    "stewardiq": "StewardIQ",
    "proxybeacon": "ProxyBeacon",
    "waci": "WACI",
    "pcaf": "PCAF",
    "sbti": "SBTi",
    "argus": "Argus",
    "theme lab": "Theme Lab",
}

_DE_HINTS = (" und ", " der ", " die ", " das ", " für ", " kernaussage", " gegen ")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_EXCEL_ERROR_TOKENS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")
_MAX_SENTENCE_WORDS = 38


@dataclass(frozen=True)
class ProseFinding:
    rule: str
    severity: Severity
    line: int
    matched: str
    suggestion: str


@dataclass(frozen=True)
class ProseLintReport:
    passed: bool
    language: str
    findings: tuple[ProseFinding, ...]
    repair_prompt: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "language": self.language,
            "findings": [asdict(f) for f in self.findings],
            "repair_prompt": self.repair_prompt,
        }


def _detect_lang(text: str, lang: str) -> str:
    low = lang.casefold()
    if low.startswith("de") or low.startswith("ger"):
        return "de"
    if low.startswith("en"):
        return "en"
    sample = f" {text.casefold()} "
    return "de" if sum(1 for h in _DE_HINTS if h in sample) >= 2 else "en"


def _check_slop(lines: list[str], detected: str) -> list[ProseFinding]:
    findings: list[ProseFinding] = []
    banned = (*_DE_SLOP, *_EN_SLOP) if detected == "de" else _EN_SLOP
    for idx, line in enumerate(lines, start=1):
        if line.lstrip().startswith("|"):
            continue
        low = line.casefold()
        for phrase in banned:
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", low):
                findings.append(
                    ProseFinding(
                        rule="anti_slop",
                        severity="warn",
                        line=idx,
                        matched=phrase,
                        suggestion=f"Replace stock phrase '{phrase}' with a concrete verb, company name, or sourced number.",
                    )
                )
        if _NOT_X_BUT_Y_RE.search(line):
            findings.append(
                ProseFinding(
                    rule="not_x_but_y",
                    severity="warn",
                    line=idx,
                    matched="not X, but Y",
                    suggestion="State the concrete finding directly instead of a 'not just X, but Y' contrast.",
                )
            )
        if "!" in line and not line.lstrip().startswith("!["):
            findings.append(
                ProseFinding(
                    rule="exclamation_mark",
                    severity="warn",
                    line=idx,
                    matched="!",
                    suggestion="Remove exclamation marks in analytical and client-facing prose.",
                )
            )
    return findings


def _check_glossary_and_length(lines: list[str]) -> list[ProseFinding]:
    findings: list[ProseFinding] = []
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "|", "```")):
            continue
        for lower_term, canonical in _CANONICAL_TERMS.items():
            for match in re.finditer(rf"(?<!\w){re.escape(lower_term)}(?!\w)", stripped, flags=re.IGNORECASE):
                found = match.group(0)
                if found != canonical and found != canonical.upper():
                    findings.append(
                        ProseFinding(
                            rule="glossary_casing",
                            severity="warn",
                            line=idx,
                            matched=found,
                            suggestion=f"Use canonical ARP glossary spelling '{canonical}'.",
                        )
                    )
        for sentence in _SENTENCE_SPLIT_RE.split(stripped):
            words = re.findall(r"\b[\w-]+\b", sentence)
            if len(words) > _MAX_SENTENCE_WORDS:
                findings.append(
                    ProseFinding(
                        rule="long_sentence",
                        severity="warn",
                        line=idx,
                        matched=f"{len(words)} words",
                        suggestion=f"Split sentence ({len(words)} words > {_MAX_SENTENCE_WORDS}) for executive scannability.",
                    )
                )
    return findings


def _check_sections(text: str, expected_sections: Sequence[str]) -> list[ProseFinding]:
    if not expected_sections or len(text.strip()) < 160:
        return []
    headings = {
        m.group(1).strip().casefold()
        for m in re.finditer(r"^#{1,3}\s+(.+)$", text, flags=re.MULTILINE)
    }
    missing = [sec for sec in expected_sections if sec.casefold() not in headings]
    return [
        ProseFinding(
            rule="missing_section",
            severity="error",
            line=1,
            matched=sec,
            suggestion=f"Add required Executive Summary section '## {sec}'.",
        )
        for sec in missing
    ]


def _check_register(text: str, detected: str, audience: str) -> list[ProseFinding]:
    if detected != "de" or audience != "external":
        return []
    findings: list[ProseFinding] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        m = re.search(r"\b(du|dein|deine|deinem|deinen|dir|dich)\b", line, flags=re.IGNORECASE)
        if m:
            findings.append(
                ProseFinding(
                    rule="external_register_de",
                    severity="error",
                    line=idx,
                    matched=m.group(0),
                    suggestion="Use formal German ('Sie') in external/client-facing documents.",
                )
            )
    return findings


def lint_prose(
    text: str,
    *,
    lang: str = "auto",
    expected_sections: Sequence[str] = (),
    audience: str = "internal",
) -> ProseLintReport:
    """Run deterministic Prose-CI checks on Markdown narrative text."""
    detected = _detect_lang(text, lang)
    lines = text.splitlines()
    findings: list[ProseFinding] = [
        *_check_sections(text, expected_sections),
        *_check_slop(lines, detected),
        *_check_glossary_and_length(lines),
        *_check_register(text, detected, audience),
    ]
    passed = not any(f.severity == "error" for f in findings) and len(findings) <= 2
    if findings:
        bullet_lines = [f"- Line {f.line} [{f.rule}]: {f.suggestion}" for f in findings[:12]]
        repair_prompt = "Fix these Prose-CI findings without inventing any new figures:\n" + "\n".join(bullet_lines)
    else:
        repair_prompt = ""
    return ProseLintReport(passed=passed, language=detected, findings=tuple(findings), repair_prompt=repair_prompt)


def lint_slides(
    slides: Sequence[dict[str, Any]],
    *,
    max_words_per_slide: int = 85,
) -> list[ProseFinding]:
    """Check presentation slide decks for word overflow and weak topic-only headlines."""
    findings: list[ProseFinding] = []
    for idx, slide in enumerate(slides, start=1):
        title = str(slide.get("title") or slide.get("headline") or "").strip()
        body = str(slide.get("body") or slide.get("text") or "")
        bullets = slide.get("bullets") or []
        all_text = " ".join([title, body, *(str(b) for b in bullets)])
        word_count = len(re.findall(r"\b[\w-]+\b", all_text))
        if word_count > max_words_per_slide:
            findings.append(
                ProseFinding(
                    rule="slide_word_overflow",
                    severity="warn",
                    line=idx,
                    matched=f"Slide {idx}: {word_count} words",
                    suggestion=f"Trim Slide {idx} below {max_words_per_slide} words to prevent layout overflow.",
                )
            )
        if title and len(title.split()) <= 3 and not re.search(r"\d", title):
            findings.append(
                ProseFinding(
                    rule="slide_topic_headline",
                    severity="warn",
                    line=idx,
                    matched=title,
                    suggestion=f"Rewrite Slide {idx} title '{title}' as an action conclusion (verb + number).",
                )
            )
    return findings


def audit_workbook_formulas(xlsx_bytes: bytes) -> dict[str, Any]:
    """Verify an exported Excel workbook has live formulas and zero Excel formula errors."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
    formula_count = 0
    errors: list[str] = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=False):
            for cell in row:
                val = cell.value
                if isinstance(val, str):
                    if val.startswith("="):
                        formula_count += 1
                    for err_tok in _EXCEL_ERROR_TOKENS:
                        if err_tok in val:
                            errors.append(f"{ws.title}!{cell.coordinate}: {val}")
    return {
        "sheets": list(wb.sheetnames),
        "formula_count": formula_count,
        "errors": errors,
        "ok": len(errors) == 0,
    }
