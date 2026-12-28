"""The answer above a `query_votes` table, written from its counts without a model (spec agent-layer-parity)."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from arp.agent.vote_summary import language

PROPOSALS_IN_TEXT = 4
_SUBJECTS = {  # as `vote_labels.vote_subject` names them, in the order of the text
    "elections": ("Wahl der Direktoren", "director elections"), "pay": ("Vergütung", "pay"), "auditor": ("Abschlussprüfer", "auditor"),
    "capital": ("Kapital", "capital"), "shareholder_proposals": ("Aktionärsanträge", "shareholder proposals"), "other": ("Sonstiges", "other"),
}  # fmt: skip

_CATEGORIES = {"governance": ("Governance", "Governance"), "say-on-pay": _SUBJECTS["pay"], "director elections": ("der Wahl der Direktoren", "director elections")}


def _pct(value: float, german: bool) -> str:
    text = f"{value:.1f}"
    return f"{text.replace('.', ',')} %" if german else f"{text}%"


_REASONS = {
    "independence": ("mangelnde Unabhängigkeit", "a lack of independence"), "overboarding": ("zu viele Mandate", "too many mandates"),
    "attendance": ("die Teilnahme an Sitzungen", "meeting attendance"), "gender_diversity": ("zu wenige Frauen im Board", "too few women on the board"),
    "voting_rights": ("ungleiche Stimmrechte", "unequal voting rights"),
}  # fmt: skip
_PARTS = {"board": ("Board", "board"), "committees": ("Ausschüsse", "committees"), "chair_and_ceo": ("Chair und CEO in einer Person", "combined chair and CEO")}
NAMES_IN_TEXT = 8  # per meeting; the table below holds all


def _names(names: list[str], german: bool) -> str:
    more = f" {'und' if german else 'and'} {len(names) - NAMES_IN_TEXT} {'weitere' if german else 'more'}" if len(names) > NAMES_IN_TEXT else ""
    return ", ".join(names[:NAMES_IN_TEXT]) + more


def _reason(summary: dict[str, Any], german: bool) -> list[str]:
    """How often the asked reason was given, and for whom."""
    given, side = summary["reason"], 0 if german else 1
    reason, items, unsaid = _REASONS[given["reason"]][side], given["items"], given["without_published_reason"]
    known = given["against_management"] - unsaid
    about = ", ".join(_SUBJECTS[s][side] for s in _SUBJECTS if s in given["subjects"])
    if german:
        said = f"**{items} von {known} begründeten Stimmen gegen das Management nennen {reason} als Grund** (Thema: {about})."
        gap = f"Ohne gespeicherten Grund: {unsaid} weitere." if unsaid else ""
    else:
        said = f"**{items} of {known} votes against management with a stored reason name {reason}** (subject: {about})."
        gap = f"Without a stored reason: {unsaid} more." if unsaid else ""
    lines = []
    for c in given["companies"]:
        parts = ", ".join(f"{_PARTS[p][side]} {n}" for p, n in c["parts"].items() if p in _PARTS)
        who = "; ".join(f"{day}: {_names(names, german)}" for day, names in c["candidates"].items())
        lines.append(f"- **{c['company']}**: {c['items']}{f' ({parts})' if parts else ''}. {who}")
    return [f"{said} {gap}".strip(), "\n".join(lines)]


def _headline(result: dict[str, Any], german: bool) -> str:
    summary, category = result["summary"], (result.get("scope") or {}).get("category")
    category = _CATEGORIES.get((category or "").strip().casefold(), (category, category))[0 if german else 1]
    items, against, meetings = summary["total_items"], summary["against_management_count"], summary["meetings_count"]
    pct, first, last = _pct(summary["against_management_pct"], german), summary.get("first_meeting"), summary.get("last_meeting")
    voted_by = result.get("voted_by") or []
    days = first if first == last else f"{first} {'bis' if german else 'to'} {last}"
    if german:
        about = f" zu {category}" if category else ""
        whose = "" if voted_by == ["our own funds"] else f" Abgestimmt hat: {' und '.join(voted_by)}." if voted_by else ""
        when = f" (Hauptversammlungen: {meetings}, {days})" if first else ""
        return f"**{against} von {items} Stimmen{about} gingen gegen die Empfehlung des Managements ({pct})**{when}.{whose}"
    about = f" on {category}" if category else ""
    whose = "" if voted_by == ["our own funds"] else f" The voter is {' and '.join(voted_by)}." if voted_by else ""
    when = f" (meetings: {meetings}, {days})" if first else ""
    return f"**{against} of {items} votes{about} went against management's recommendation ({pct})**{when}.{whose}"


def _companies(summary: dict[str, Any], german: bool) -> list[str]:
    """One line per company: its total, then each subject. Nothing when the read covers too many companies."""
    of = "von" if german else "of"
    subjects: defaultdict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in summary.get("by_subject") or []:
        subjects[row["company"]][row["subject"]] = row
    lines = []
    for company, found in subjects.items():
        against, items = (sum(r[key] for r in found.values()) for key in ("against_management", "items"))
        parts = [f"{names[0 if german else 1]} {found[s]['against_management']} {of} {found[s]['items']}"
                 for s, names in _SUBJECTS.items() if s in found]
        lines.append(f"- **{company}**: {against} {of} {items} {'gegen das Management' if german else 'against management'} ({', '.join(parts)})")
    return lines


def _supported(summary: dict[str, Any], german: bool) -> str | None:
    """Proposals the management opposed and the vote supported, newest first, the same text once with every company."""
    by_text: defaultdict[str, list[str]] = defaultdict(list)
    for vote in summary.get("notable") or []:
        if vote.get("vote") == "for" and vote.get("management_recommendation") == "against" and vote.get("description"):
            text = vote["description"].rstrip(".")
            if vote.get("issuer") and vote["issuer"] not in by_text[text]:
                by_text[text].append(vote["issuer"])
    if not by_text:
        return None
    said = [f"{text} ({', '.join(issuers)})" if issuers else text for text, issuers in list(by_text.items())[:PROPOSALS_IN_TEXT]]
    return ("Zuletzt gegen das Management unterstützt: " if german else "Most recently supported against management: ") + "; ".join(said) + "."


def sentence(question: str, result: dict[str, Any]) -> str | None:
    """How often the votes went against management, per company and subject; None when no vote was found."""
    summary = result["summary"]
    german = language(question) == "German"
    if summary.get("reason") and summary["reason"]["against_management"]:
        parts = _reason(summary, german)
    elif not summary.get("total_items"):
        return None
    else:
        parts = [_headline(result, german), "\n".join(_companies(summary, german)), _supported(summary, german)]
    if absent := [c["query"] for c in (result.get("scope") or {}).get("companies") or [] if not c["meetings"]]:
        parts.append(("Keine Stimmen gefunden für: " if german else "No votes found for: ") + ", ".join(absent) + ".")
    if n := summary.get("not_governance_count"):
        parts.append(f"Nicht mitgezählt: {n} {'Aktionärsantrag zu einem anderen Thema' if n == 1 else 'Aktionärsanträge zu anderen Themen'}, etwa KI-Berichte oder Kinderschutz." if german
                     else f"Not counted: {n} shareholder proposal{'' if n == 1 else 's'} on other matters, such as reports on AI or child safety.")
    return "\n\n".join(p for p in parts if p)
