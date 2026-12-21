"""The model-written summary of a proxy-vote read (spec ask-voting-answers, item 7): when it is asked for, the language
and headings the prompt names, and the one model call that writes it."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from pydantic import BaseModel

from arp.agent.narrative_check import unverified_numbers

SUMMARY_CAPABILITIES = ("query_votes", "query_stewardship_brief")
SUMMARY_TIMEOUT_S = 120
MAX_ROWS = 30  # of the read's rows the prompt shows; the summary figures hold the whole scope
_FORMAT_SUFFIX = re.compile(r"\s*\[Output format:\s*[^\]]+\]\s*$", re.IGNORECASE)
_BRIEF_SUFFIX = re.compile(r"\[Output format:\s*Executive Brief\]\s*$", re.IGNORECASE)
_GERMAN_WORDS = re.compile(
    r"\b(der|die|das|und|unsere|unserer|wie|wo|welche|erstelle|zusammenfassung|abstimmung|abstimmungen)\b", re.IGNORECASE)
_HEADINGS = {
    "German": ("Kernaussage", "Themen", "Auffällige Abstimmungen", "Entwicklung"),
    "English": ("Bottom line", "Themes", "Notable votes", "Trend"),
}


class VoteSummaryNarrative(BaseModel):
    markdown: str


def asked_for(question: str, write_summary: bool) -> bool:
    """The router model set `write_summary`, or the question ends with the Executive Brief format suffix."""
    return write_summary or bool(_BRIEF_SUFFIX.search(question))


def language(question: str) -> str:
    plain = _FORMAT_SUFFIX.sub("", question)
    return "German" if re.search("[äöüß]", plain, re.IGNORECASE) or _GERMAN_WORDS.search(plain) else "English"


def _years(result: dict[str, Any]) -> int:
    summary = result.get("summary")
    by_year = summary.get("by_year") if isinstance(summary, dict) else None
    return len(by_year) if isinstance(by_year, dict) else 0


def prompts(question: str, result: dict[str, Any]) -> tuple[str, str]:
    """(system, user) prompt for the summary: output language, the four headings in order, how to treat dates, percentages,
    numbers and the trend."""
    lang = language(question)
    headings = ", ".join(f"`{h}`" for h in _HEADINGS[lang])
    trend = (
        f"Under `{_HEADINGS[lang][3]}` compare `against_management_pct` year by year from `by_year`."
        if _years(result) >= 2 else
        f"Under `{_HEADINGS[lang][3]}` say that only one year is in scope."
    )
    system = (
        f"You write a short executive summary of a proxy-voting result, in {lang}. Use only the result you are given. "
        f"Write Markdown with these `##` headings, in this order: {headings}. Write dates as YYYY-MM-DD. "
        "Take percentages from the `_pct` fields. Copy every number exactly as it appears in the result, with a decimal point and no thousands separator; never compute a new one. "
        f"{trend}"
    )
    shown = {k: (v[:MAX_ROWS] if k == "rows" and isinstance(v, list) else v) for k, v in result.items() if k != "provenance"}
    warnings = (result.get("provenance") or {}).get("warnings") if isinstance(result.get("provenance"), dict) else None
    if warnings:
        shown["warnings"] = warnings
    return system, f"Question: {_FORMAT_SUFFIX.sub('', question)}\nResult (JSON):\n{json.dumps(shown, default=str)}"


async def write_summary(llm: Any, question: str, result: dict[str, Any]) -> dict[str, Any]:
    """`{narrative, narrative_unverified}` for the turn; `narrative` stays None on a timeout or a model error."""
    system, prompt = prompts(question, result)
    try:
        out, _usage = await asyncio.wait_for(
            llm.complete_structured(system=system, prompt=prompt, output_model=VoteSummaryNarrative), SUMMARY_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - the read's own answer stands, the turn stays done
        return {"narrative": None, "narrative_unverified": []}
    return {"narrative": out.markdown, "narrative_unverified": unverified_numbers(out.markdown, result)}
