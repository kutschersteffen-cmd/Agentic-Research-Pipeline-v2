"""What a written answer about proxy votes must look like (spec ask-voting-answers): the language and the four headings.
The loop (`arp/agent/loop.py`) puts these rules in the system prompt of every step after a vote read."""
from __future__ import annotations

import re
from typing import Any

SUMMARY_CAPABILITIES = ("query_votes", "query_stewardship_brief")
_FORMAT_SUFFIX = re.compile(r"\s*\[Output format:\s*[^\]]+\]\s*$", re.IGNORECASE)
_GERMAN_WORDS = re.compile(
    r"\b(der|die|das|und|unsere|unserer|wie|wieso|warum|wir|wo|welche|erstelle|zusammenfassung|abstimmung|abstimmungen|abgestimmt|stimmen|bei|zur|zum|zeige|mir|haben|unternehmensanalyse|firmenanalyse|analyse\s+(?:von|zu|über)|bitte|analysiere|fassung)\b", re.IGNORECASE)
_ASKED_IN = re.compile(r",?\s*\b(?:in|auf)\s+(?P<name>english|englisch|german|deutsch)(?=\s*(?:[.,;:!?\[]|$))", re.IGNORECASE)
_HEADINGS = {
    "German": ("Kernaussage", "Themen", "Auffällige Abstimmungen", "Entwicklung"),
    "English": ("Bottom line", "Themes", "Notable votes", "Trend"),
}


def without_language(question: str) -> str:
    """The question without "in English" or "auf Deutsch"."""
    return _ASKED_IN.sub("", question)


def language(question: str) -> str:
    """The language that the question asks for, else the one that it is written in."""
    plain = _FORMAT_SUFFIX.sub("", question)
    if asked := _ASKED_IN.search(plain):
        return "English" if asked["name"].casefold().startswith("engl") else "German"
    return "German" if re.search("[äöüß]", plain, re.IGNORECASE) or _GERMAN_WORDS.search(plain) else "English"


def _years(result: dict[str, Any]) -> int:
    summary = result.get("summary")
    by_year = summary.get("by_year") if isinstance(summary, dict) else None
    return len(by_year) if isinstance(by_year, dict) else 0


def _whose(result: dict[str, Any], lang: str) -> str:
    voted_by = result.get("voted_by")
    return f"Under `{_HEADINGS[lang][0]}` say first whose votes these are: {' and '.join(voted_by)}. " if voted_by else ""


def rules(question: str, result: dict[str, Any]) -> str:
    """The instructions for the written answer about a vote read: output language, the four headings in order, how to
    treat dates, percentages, numbers and the trend."""
    lang = language(question)
    headings = ", ".join(f"`{h}`" for h in _HEADINGS[lang])
    trend = (
        f"Under `{_HEADINGS[lang][3]}` compare `against_management_pct` year by year from `by_year`."
        if _years(result) >= 2 else
        f"Under `{_HEADINGS[lang][3]}` say that only one year is in scope."
    )
    return (
        f"When you answer about proxy votes, write a short executive summary in {lang}. Use only the result you are given. "
        f"Write Markdown with these `##` headings, in this order: {headings}. Write dates as YYYY-MM-DD. "
        "Never write a field name in the text. " + _whose(result, lang) +
        "Take percentages from the `_pct` fields. Copy every number exactly as it appears in the result, with a decimal point and no thousands separator; never compute a new one. "
        "`for_count` and `against_count` are votes on the proposal, not on management's side; only the `against_management` fields say "
        "how often a vote went against management's recommendation. When the question asks why, give the stored `rationale` or "
        f"`override_reason`; when there is none, say under `{_HEADINGS[lang][0]}` that no reasons are stored. "
        f"{trend}"
    )
