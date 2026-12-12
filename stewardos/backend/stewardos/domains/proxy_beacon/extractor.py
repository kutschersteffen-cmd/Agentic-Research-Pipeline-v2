"""Deterministic DEF 14A / 10-K governance fact extractor (ProxyBeacon-class).

Separates objective governance fact extraction from subjective judgment:
every extracted number or boolean is anchored to a verbatim source quote and chunk_id.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedGovernanceFact:
    fact_code: str
    fact_label: str
    value_numeric: float | None
    value_bool: bool | None
    value_text: str | None
    source_chunk_id: str | None
    verbatim_quote: str


_PATTERNS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "board_independence_pct",
        "Board Independence (%)",
        re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s+independent\s+directors", re.IGNORECASE),
        "float",
    ),
    (
        "ceo_pay_vs_peer_ratio",
        "CEO Pay vs Peer Median",
        re.compile(r"(\d+(?:\.\d+)?)\s*x\s+peer(?:\s+group)?\s+median", re.IGNORECASE),
        "float",
    ),
    (
        "prior_say_on_pay_support_pct",
        "Prior Year Say-on-Pay Support (%)",
        re.compile(
            r"(?:say[- ]on[- ]pay\s+support\s+(?:of\s+)?(\d{1,3}(?:\.\d+)?)\s*%|"
            r"(\d{1,3}(?:\.\d+)?)\s*%\s+support\s+for\s+say[- ]on[- ]pay)",
            re.IGNORECASE,
        ),
        "float",
    ),
    (
        "auditor_tenure_years",
        "External Auditor Tenure (Years)",
        re.compile(r"auditor\s+tenure\s+(?:of\s+)?(\d{1,3})\s+(?:consecutive\s+)?years?", re.IGNORECASE),
        "float",
    ),
    (
        "non_audit_fee_pct",
        "Non-Audit Fees Share (%)",
        re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s+non[- ]audit\s+fees", re.IGNORECASE),
        "float",
    ),
    (
        "director_public_boards",
        "Nominee Public Board Mandates",
        re.compile(r"(?:sits\s+on|lists)\s+(\d{1,2})\s+(?:active\s+)?public(?:\s+company)?\s+boards?", re.IGNORECASE),
        "float",
    ),
    (
        "transition_plan_score",
        "Transition Plan Score",
        re.compile(r"transition\s+plan\s+score\s*(?:of\s+|:?\s*)(\d{1,3}(?:\.\d+)?)\s*/\s*100", re.IGNORECASE),
        "float",
    ),
]


def _extract_sentence(text: str, start: int, end: int) -> str:
    left = text.rfind(".", 0, start)
    right = text.find(".", end)
    s = text[left + 1 : (right + 1 if right != -1 else len(text))].strip()
    return s[:300]


def extract_governance_facts_from_text(
    text: str, source_chunk_id: str | None = None
) -> list[ExtractedGovernanceFact]:
    """Deterministically extract objective governance facts + verbatim quotes from filing text."""
    found: list[ExtractedGovernanceFact] = []
    seen_codes: set[str] = set()

    for code, label, pattern, kind in _PATTERNS:
        m = pattern.search(text)
        if not m or code in seen_codes:
            continue
        raw_val = next((g for g in m.groups() if g is not None), None)
        if raw_val is None:
            continue
        quote = _extract_sentence(text, m.start(), m.end())
        found.append(
            ExtractedGovernanceFact(
                fact_code=code,
                fact_label=label,
                value_numeric=float(raw_val) if kind == "float" else None,
                value_bool=None,
                value_text=None,
                source_chunk_id=source_chunk_id,
                verbatim_quote=quote,
            )
        )
        seen_codes.add(code)

    # Boolean check: CEO sitting on >2 external boards
    ceo_match = re.search(r"chief\s+executive\s+officer|ceo\s+nominee", text, re.IGNORECASE)
    if ceo_match and "is_ceo_director" not in seen_codes:
        found.append(
            ExtractedGovernanceFact(
                fact_code="is_ceo_director",
                fact_label="Nominee is an Active CEO",
                value_numeric=None,
                value_bool=True,
                value_text=None,
                source_chunk_id=source_chunk_id,
                verbatim_quote=_extract_sentence(text, ceo_match.start(), ceo_match.end()),
            )
        )

    return found
