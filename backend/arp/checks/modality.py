"""Layer-2 epistemic modality & negation contradiction checks for boolean disclosures.

Prevents false-positive boolean `True` extractions when every grounded citation either:
1. Explicitly negates the claimed disclosure (`modality.negation_contradiction`, BLOCK), or
2. Expresses only aspirational intent on a concrete "walk" indicator (`modality.aspiration_only_walk`, WARN).
"""

from __future__ import annotations

import re
from typing import Literal

from arp.checks.types import CheckContext
from arp.schemas.datapoints import (
    CheckOutcome,
    CheckResult,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    Severity,
    ValueState,
)

ModalityKind = Literal[
    "COMMITMENT",
    "HISTORICAL_FACT",
    "ASPIRATION",
    "CONDITIONAL",
    "NEGATION",
    "NEUTRAL",
]

_NEGATION_RE = re.compile(
    r"\b(?:"
    r"have not been set|has not been set|"
    r"not yet (?:been )?(?:set|established|adopted|defined|validated)|"
    r"no (?:company-wide |group-wide )?(?:climate |net[- ]zero |ghg )?targets? (?:have|has) been|"
    r"do(?:es)? not (?:currently )?(?:have|report|disclose|set|adopt|validate)|"
    r"currently no (?:plan|target|strategy|validated)|"
    r"not (?:applicable|disclosed|reported)"
    r")\b",
    re.IGNORECASE,
)

# A question asking for "reasons for the exclusion" or starting "If X is reported, does ..." is answered Yes by
# "Category 11 is not applicable" or "credits are not used": the negation check would block a correct Yes.
_ALLOWS_NEGATIVE_DISCLOSURE_RE = re.compile(r"\bexclu\w+|^\s*if\b", re.IGNORECASE)

_CONDITIONAL_RE = re.compile(
    r"\b(?:"
    r"subject to|contingent upon|depends on|dependent on|provided that|assuming"
    r")\b",
    re.IGNORECASE,
)

_COMMITMENT_RE = re.compile(
    r"\b(?:"
    r"commit(?:s|ted)? to|"
    r"sbti[- ]validated|"
    r"binding target|"
    r"approved by the (?:board|supervisory)|"
    r"target(?:s|ing)?\s+(?:a|to|of)\s+[^.\n]{0,40}\d|"
    r"reduce\s+(?:our\s+)?(?:absolute|specific|gross|net|scope\s+[123])[^.\n]{0,60}(?:by\s+\d|to\s+[<]?\d)"
    r")\b",
    re.IGNORECASE,
)

_HISTORICAL_FACT_RE = re.compile(
    r"\b(?:amounted to|totaled|totalled|reached|accounted for|stood at|was|were)\s+"
    r"[^.\n]{0,30}(?:€|\$|£|\d[\d,\.]*\s*(?:%|million|billion|mt|kt|kg|mwh|gwh|tco2e?))",
    re.IGNORECASE,
)

_ASPIRATION_RE = re.compile(
    r"\b(?:"
    r"aspire(?:s)?|ambition|aim(?:s|ing)? to|strive(?:s)?|intend(?:s)? to|"
    r"vision|seeks? to|explore(?:s|ing)? potential"
    r")\b",
    re.IGNORECASE,
)


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_SUBJECT_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "does", "company", "report",
        "disclose", "disclosed", "has", "have", "are", "its", "their", "into", "over", "under",
        "true", "false", "yes", "no", "indicator", "boolean", "plan", "climate",
    }
)


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s and s.strip()]


def _classify_single_sentence(sentence: str) -> ModalityKind:
    if _NEGATION_RE.search(sentence):
        return "NEGATION"
    if _CONDITIONAL_RE.search(sentence):
        return "CONDITIONAL"
    if _COMMITMENT_RE.search(sentence):
        return "COMMITMENT"
    if _HISTORICAL_FACT_RE.search(sentence):
        return "HISTORICAL_FACT"
    if _ASPIRATION_RE.search(sentence):
        return "ASPIRATION"
    return "NEUTRAL"


def _extract_subject_keywords(spec: FieldDefinition) -> list[str]:
    raw = " ".join(filter(None, [spec.name, spec.description, spec.field_id.replace("_", " ")]))
    tokens = re.findall(r"[a-z0-9]{3,}", raw.lower())
    return list(dict.fromkeys(t for t in tokens if t not in _SUBJECT_STOPWORDS))[:12]


def classify_modality(quote: str) -> ModalityKind:
    """Classify the epistemic modality of a disclosure quote with strict precedence."""
    text = (quote or "").strip()
    if not text:
        return "NEUTRAL"
    return _classify_single_sentence(text)


def classify_modality_for_field(quote: str, subject_keywords: list[str] | None = None) -> ModalityKind:
    """Sentence-scoped, subject-bound modality classification.

    Prevents false-positive NEGATION blocks when a multi-sentence passage states a concrete
    commitment or historical fact for the requested field alongside an unrelated disclaimer
    (e.g. 'Scope 3 totaled 24.25 MtCO2e. The Group does not report Category 15.').
    """
    text = (quote or "").strip()
    if not text:
        return "NEUTRAL"
    sentences = _split_sentences(text)
    if len(sentences) <= 1:
        return _classify_single_sentence(text)

    kws = [k.lower() for k in (subject_keywords or []) if len(k) >= 3]
    sent_mods = [(s, _classify_single_sentence(s)) for s in sentences]

    # Prefer sentences mentioning the target field's subject when keywords are available.
    relevant = [(s, m) for s, m in sent_mods if kws and any(k in s.lower() for k in kws)]
    pool = relevant or sent_mods

    # A concrete affirmative commitment/fact on the target subject outweighs an unrelated disclaimer.
    for _, m in pool:
        if m in ("COMMITMENT", "HISTORICAL_FACT"):
            return m
    for _, m in pool:
        if m == "NEGATION":
            return "NEGATION"
    for _, m in pool:
        if m == "CONDITIONAL":
            return "CONDITIONAL"
    for _, m in pool:
        if m == "ASPIRATION":
            return "ASPIRATION"
    return "NEUTRAL"


def check_boolean_modality(spec: FieldDefinition, field: ExtractedField, _ctx: CheckContext) -> list[CheckResult]:
    """Layer-2 check verifying grounded quotes do not negate or merely aspire on a True boolean."""
    if spec.data_type != FieldDataType.BOOLEAN or spec.indicator_kind is None:  # only transition-plan indicators; other booleans check as on main
        return []
    grounded_quotes = [
        (c.span_text or c.quote).strip()
        for c in field.citations
        if c.grounded and (c.span_text or c.quote or "").strip()
    ]
    if field.value_state != ValueState.FOUND or field.value is not True or not grounded_quotes:
        return [
            CheckResult(check_id="modality.negation_contradiction", layer=2, outcome=CheckOutcome.NOT_APPLICABLE, severity=Severity.BLOCK),
            CheckResult(check_id="modality.aspiration_only_walk", layer=2, outcome=CheckOutcome.NOT_APPLICABLE, severity=Severity.WARN),
        ]

    if _ALLOWS_NEGATIVE_DISCLOSURE_RE.search(spec.description):  # a stated exclusion or non-use is itself the answer
        return [
            CheckResult(check_id="modality.negation_contradiction", layer=2, outcome=CheckOutcome.NOT_APPLICABLE, severity=Severity.BLOCK),
            CheckResult(check_id="modality.aspiration_only_walk", layer=2, outcome=CheckOutcome.NOT_APPLICABLE, severity=Severity.WARN),
        ]

    subject_kws = _extract_subject_keywords(spec)
    modalities = [classify_modality_for_field(q, subject_kws) for q in grounded_quotes]
    all_negation = all(m == "NEGATION" for m in modalities)
    neg_res = CheckResult(
        check_id="modality.negation_contradiction",
        layer=2,
        outcome=CheckOutcome.FAIL if all_negation else CheckOutcome.PASS,
        severity=Severity.BLOCK,
        detail="All grounded citations explicitly negate the True boolean claim." if all_negation else "",
    )

    if spec.indicator_kind != "walk":
        asp_res = CheckResult(
            check_id="modality.aspiration_only_walk",
            layer=2,
            outcome=CheckOutcome.NOT_APPLICABLE,
            severity=Severity.WARN,
        )
    else:
        all_aspiration = all(m == "ASPIRATION" for m in modalities)
        asp_res = CheckResult(
            check_id="modality.aspiration_only_walk",
            layer=2,
            outcome=CheckOutcome.FAIL if all_aspiration else CheckOutcome.PASS,
            severity=Severity.WARN,
            detail="Walk indicator supported only by aspirational language." if all_aspiration else "",
        )

    return [neg_res, asp_res]
