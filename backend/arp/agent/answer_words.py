"""The fixed words of an answer's files in the language of its question (English or German)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from arp.agent.vote_summary import language

Say = Callable[[str], str]

_GERMAN = {
    "ARP v2 Research & Stewardship Brief": "ARP v2 Research- und Stewardship-Bericht", "Numbers Verified": "Zahlen geprüft", "Check Figures": "Zahlen prüfen",
    "ARP answer": "ARP-Antwort", "Answer": "Antwort", "Exported": "Exportiert am", "Key figures": "Kennzahlen", "Result": "Ergebnis", "Rows": "Zeilen",
    "Showing first {n} of {all} rows.": "Die ersten {n} von {all} Zeilen.",
    "Route": "Weg", "Capability": "Funktion", "Reason": "Grund", "Skill": "Skill",
    "A common question, answered from the stored data without a model.": "Eine häufige Frage, ohne Modell aus den gespeicherten Daten beantwortet.",
    "Votes": "Stimmen", "Against Management": "Gegen das Management", "With A Reason": "Davon begründet", "Naming This Reason": "Nennen diesen Grund",
    "Votes naming this reason": "Stimmen mit diesem Grund", "Total Items": "Stimmen insgesamt", "Meetings Count": "Hauptversammlungen", "For Count": "Dafür",
    "Against Count": "Dagegen", "Abstain Count": "Enthaltungen", "Withhold Count": "Stimme verweigert", "Against Management Count": "Gegen das Management",
    "Override Count": "Abweichungen von der Regel",
    "Meeting Date": "Datum", "Issuer Name": "Unternehmen", "Company": "Unternehmen", "Company Name": "Unternehmen", "Name": "Name", "Description": "Vorschlag",
    "Vote": "Stimme", "Management Recommendation": "Empfehlung des Managements", "Rationale": "Begründung", "Meeting Type": "Art der Versammlung",
    "Value": "Wert", "Unit": "Einheit", "Sector": "Sektor", "Country": "Land", "Weight Pct": "Gewicht", "Rank": "Rang", "Period End": "Periodenende",
}  # fmt: skip
_VOTES = {"for": ("For", "Dafür"), "against": ("Against", "Dagegen"), "abstain": ("Abstain", "Enthaltung"), "withhold": ("Withhold", "Stimme verweigert")}


def _german(text: str) -> str:
    return _GERMAN.get(text, text)


def is_german(payload: dict[str, Any]) -> bool:
    work = payload.get("assignment") or {}  # a second version of an analysis keeps the language of the first question
    return (work.get("language") or language(str(payload.get("question") or ""))) == "German"


def words_of(payload: dict[str, Any]) -> Say:
    """Says a fixed text, heading or column name in the language of the question; an unknown one stays English."""
    return _german if is_german(payload) else str


def vote_word(vote: Any, german: bool) -> Any:
    return _VOTES[vote.casefold()][german] if isinstance(vote, str) and vote.casefold() in _VOTES else vote
