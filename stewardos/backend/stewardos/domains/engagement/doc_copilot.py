"""Deterministic post-call documentation co-pilot for Engagement notes & transcripts.

Extracts structured management commitments (description, owner, due date, linked KPI,
target value) from raw call notes/transcripts without relying on unverified LLM guesses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_COMMITMENT_VERB_RE = re.compile(
    r"\b(commit(?:ted|s)?|agree(?:d|s)?|will\s+(?:publish|disclose|reduce|achieve|target|align|present|submit)|"
    r"pledge(?:d|s)?|plan(?:s|ned)?\s+to)\b",
    re.IGNORECASE,
)
_OWNER_RE = re.compile(
    r"\b(CFO|CEO|Chief\s+Financial\s+Officer|Chief\s+Sustainability\s+Officer|"
    r"Head\s+of\s+Sustainability|Lead\s+Independent\s+Director|Corporate\s+Secretary|Board\s+Chair)\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(202[6-9]|203[0-5])\b")
_QUARTER_RE = re.compile(r"\bQ([1-4])\s*(202[6-9]|203[0-5])\b", re.IGNORECASE)
_SCORE_RE = re.compile(r"(?:score|transition\s+plan).*?(?:>=?|to|at\s+least)\s*(\d{1,3}(?:\.\d+)?)", re.IGNORECASE)
_CARBON_RE = re.compile(
    r"(?:carbon\s+intensity|emissions|waci).*?(?:<=?|below|to)\s*(\d{1,4}(?:\.\d+)?)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ExtractedCommitment:
    description: str
    company_owner: str
    due_date: str
    linked_kpi_code: str | None
    target_value: float | None


def _infer_due_date(sentence: str) -> str:
    qm = _QUARTER_RE.search(sentence)
    if qm:
        q, yr = int(qm.group(1)), int(qm.group(2))
        month_day = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}[q]
        return date(yr, month_day[0], month_day[1]).isoformat()
    ym = _YEAR_RE.search(sentence)
    if ym:
        return date(int(ym.group(1)), 12, 31).isoformat()
    return date(2027, 6, 30).isoformat()


def extract_commitments_from_notes(notes_text: str) -> list[ExtractedCommitment]:
    """Deterministically extract candidate management commitments from call notes/transcripts."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", notes_text) if s.strip()]
    extracted: list[ExtractedCommitment] = []

    for sent in sentences:
        if not _COMMITMENT_VERB_RE.search(sent):
            continue
        owner_m = _OWNER_RE.search(sent)
        owner = owner_m.group(1) if owner_m else "Investor Relations / Management"
        due = _infer_due_date(sent)

        kpi_code: str | None = None
        target_val: float | None = None
        sm = _SCORE_RE.search(sent)
        cm = _CARBON_RE.search(sent)
        if sm:
            kpi_code = "transition_plan_score"
            target_val = float(sm.group(1))
        elif cm:
            kpi_code = "carbon_intensity_tco2e_per_musd"
            target_val = float(cm.group(1))

        extracted.append(
            ExtractedCommitment(
                description=sent[:280],
                company_owner=owner,
                due_date=due,
                linked_kpi_code=kpi_code,
                target_value=target_val,
            )
        )

    return extracted
