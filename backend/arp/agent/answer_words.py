"""The fixed words of an answer's files in the language of its question (English or German)."""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from arp.agent.vote_summary import language

Say = Callable[[str], str]

_GERMAN = {
    "ARP v2 Research & Stewardship Brief": "ARP v2 Research- und Stewardship-Bericht", "Numbers Verified": "Zahlen geprüft", "Check Figures": "Zahlen prüfen", "Figures left out": "Weggelassene Zahlen",
    "Figure": "Kennzahl", "Fiscal Year To": "Geschäftsjahr bis", "Filed": "Eingereicht am", "Form": "Formular", "Reports": "Inhalt", "Section": "Abschnitt", "Passage": "Textstelle", "Url": "Link",
    "Theme": "Thema", "Status": "Stand",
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

# What the app itself writes about a plan or a calculation nobody has checked: the page writes it in English.
_SENTENCES = [(re.compile(f"^{english}$"), german) for english, german in (
    (r"\*\*Not accepted\.\*\* ARP wrote its own code for this result, and nobody has reviewed it\.", "**Nicht angenommen.** ARP hat für dieses Ergebnis eigenen Code geschrieben, und niemand hat es geprüft."),
    (r"\*\*Not accepted\.\*\* A person discarded this result\.", "**Nicht angenommen.** Eine Person hat dieses Ergebnis verworfen."),
    (r"Nobody has approved this plan yet\.", "Diesen Plan hat noch niemand freigegeben."),
    (r"Approved by (.+)\.", r"Freigegeben von \1."),
    (r"One step\.", "Ein Schritt."),
    (r"(\w+) steps\. Each one builds on the steps before\.", lambda m: f"{_COUNTS.get(m[1], m[1])} Schritte. Jeder baut auf den vorherigen auf."),
    (r"ARP changed the steps as you asked: “(.+)”\. Please check them again\.", r"ARP hat die Schritte wie gewünscht geändert: „\1“. Bitte prüfe sie noch einmal."),
    (r"Approved\. The plan has not started yet\.", "Freigegeben. Der Plan hat noch nicht begonnen."),
    (r"Approved\. Step (\d+) of (\d+) is running\. .+", r"Freigegeben. Schritt \1 von \2 läuft."),
    (r"Step (\d+) of (\d+) waits for your review\.", r"Schritt \1 von \2 wartet auf deine Prüfung."),
    (r"The plan is done\. .+", "Der Plan ist fertig."),
    (r"The plan was stopped\.", "Der Plan wurde gestoppt."),
    (r"The plan stopped at step (\d+)\. The finished steps are kept\.", r"Der Plan hat bei Schritt \1 angehalten. Die fertigen Schritte bleiben erhalten."),
)]  # fmt: skip
_COUNTS = {"Two": "Zwei", "Three": "Drei", "Four": "Vier", "Five": "Fünf", "Six": "Sechs", "Seven": "Sieben", "Eight": "Acht"}
_PLAN_COLUMNS = {"step": "Schritt", "task": "Aufgabe", "settings": "Einstellungen", "state": "Stand", "run": "Lauf"}
_PLAN_WORDS = {
    "Choose the companies": "Unternehmen auswählen", "Match the company names": "Unternehmensnamen zuordnen", "Find the documents": "Dokumente finden",
    "Extract the values": "Werte extrahieren", "Read the filed figures": "Gemeldete Zahlen lesen", "Write the report": "Bericht schreiben",
    "Planned": "Geplant", "Next": "Als Nächstes", "Running": "Läuft", "Your review": "Deine Prüfung", "Done": "Fertig", "Failed": "Fehlgeschlagen", "Stopped": "Gestoppt",
}  # fmt: skip
_SETTINGS = {"Companies": "Unternehmen", "Theme": "Thema", "Source": "Quelle", "Document types": "Dokumentarten", "Schema": "Schema", "Market": "Markt", "Title": "Titel",
             "Goal": "Ziel", "Qualitative notes": "Notizen", "Template": "Vorlage", "Profile": "Profil", "Purpose": "Zweck", "Detail": "Detailgrad"}  # fmt: skip
_SETTING = re.compile(rf"(^|\. )({'|'.join(_SETTINGS)}): ")


def _german(text: str) -> str:
    return _GERMAN.get(text, text)


def is_german(payload: dict[str, Any]) -> bool:
    work = payload.get("assignment") or {}  # a second version of an analysis keeps the language of the first question
    return (work.get("language") or language(str(payload.get("question") or ""))) == "German"


def words_of(payload: dict[str, Any]) -> Say:
    """Says a fixed text, heading or column name in the language of the question; an unknown one stays English."""
    return _german if is_german(payload) else str


def _german_sentence(line: str) -> str:
    return next((pattern.sub(german, line) for pattern, german in _SENTENCES if pattern.match(line)), line)


def _german_step(row: dict[str, Any]) -> dict[str, Any]:
    words = {key: _PLAN_WORDS.get(value, value) if key in ("task", "state") else value for key, value in row.items()}
    if isinstance(settings := row.get("settings"), str):
        words["settings"] = _SETTING.sub(lambda m: f"{m[1]}{_SETTINGS[m[2]]}: ", settings)
    return {_PLAN_COLUMNS.get(key, key): value for key, value in words.items()}


def in_question_language(payload: dict[str, Any]) -> dict[str, Any]:
    """The payload with the app's own sentences about a plan or an unchecked calculation, and a plan's steps, in the
    language of the question. What a person or a model wrote stays as it is."""
    if payload.get("checked", True) or not is_german(payload):
        return payload
    narrative, result = payload.get("narrative"), payload.get("result")
    if isinstance(narrative, str):
        payload = {**payload, "narrative": "\n".join(map(_german_sentence, narrative.split("\n")))}
    if payload.get("route") == "plan" and isinstance(result, dict) and isinstance(result.get("steps"), list):
        payload = {**payload, "result": {"Schritte": [_german_step(row) for row in result["steps"]]}}
    return payload


def vote_word(vote: Any, german: bool) -> Any:
    return _VOTES[vote.casefold()][german] if isinstance(vote, str) and vote.casefold() in _VOTES else vote
