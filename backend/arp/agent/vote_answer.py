"""The answer above a `query_votes` table, written from its counts without a model (spec agent-layer-parity)."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from arp.agent.counted import counted, plain
from arp.agent.vote_reason_names import name as reason_name
from arp.agent.vote_summary import language

PROPOSALS_IN_TEXT = 4
REASONS_SHOWN = 15
SUBJECTS = {  # as `vote_labels.vote_subject` names them, in the order of the text
    "elections": ("Wahl der Direktoren", "director elections"), "pay": ("Vergütung", "pay"), "auditor": ("Abschlussprüfer", "auditor"),
    "capital": ("Kapital", "capital"), "shareholder_proposals": ("Aktionärsanträge", "shareholder proposals"), "other": ("Sonstiges", "other"),
}  # fmt: skip

_CATEGORIES = {"governance": ("Governance", "Governance"), "say-on-pay": SUBJECTS["pay"], "director elections": ("der Wahl der Direktoren", "director elections")}


def _pct(value: float, german: bool) -> str:
    text = f"{value:.1f}"
    return f"{text.replace('.', ',')} %" if german else f"{text}%"


REASONS = {
    "independence": ("mangelnde Unabhängigkeit", "a lack of independence"), "overboarding": ("zu viele Mandate", "too many mandates"),
    "attendance": ("die Teilnahme an Sitzungen", "meeting attendance"), "gender_diversity": ("zu wenige Frauen im Board", "too few women on the board"),
    "voting_rights": ("ungleiche Stimmrechte", "unequal voting rights"),
}  # fmt: skip
_PARTS = {"board": ("Board", "board"), "committees": ("Ausschüsse", "committees"), "chair_and_ceo": ("Chair und CEO in einer Person", "combined chair and CEO")}
_EXPECTED = {  # our short wording of the guidelines (stewardship/data/guideline_sections.json); a text not listed stays English
    "More than half of the board is independent; at controlled companies and in emerging markets at least a third.":
        "Mehr als die Hälfte des Boards ist unabhängig, bei kontrollierten Unternehmen und in Schwellenländern mindestens ein Drittel.",
    "Independent members make up at least half of the audit, remuneration and nomination committees.":
        "Unabhängige Mitglieder stellen mindestens die Hälfte des Prüfungs-, Vergütungs- und Nominierungsausschusses.",
    "The chairs of the board, the audit and the remuneration committee are independent.":
        "Die Vorsitzenden des Boards, des Prüfungs- und des Vergütungsausschusses sind unabhängig.",
    "Executives do not sit on the audit, remuneration or nomination committee.":
        "Mitglieder der Geschäftsleitung sitzen nicht im Prüfungs-, Vergütungs- oder Nominierungsausschuss.",
    "One person is chair and CEO only with a lead independent director and an independent board.":
        "Eine Person ist nur dann Chair und CEO zugleich, wenn es einen führenden unabhängigen Direktor und ein unabhängiges Board gibt.",
    "The board and its committees are independent enough.": "Das Board und seine Ausschüsse sind ausreichend unabhängig.",
    "A non-executive holds at most five seats, an executive at most three with the own board. A seat as CEO, chair or audit committee chair counts twice.":
        "Ein nicht geschäftsführendes Mitglied hat höchstens fünf Mandate, ein geschäftsführendes höchstens drei einschließlich des eigenen Boards. "
        "Ein Mandat als CEO, Chair oder Vorsitz des Prüfungsausschusses zählt doppelt.",
    "Directors attend at least 75% of the meetings, and attendance is disclosed per person.":
        "Direktoren nehmen an mindestens 75% der Sitzungen teil, und die Teilnahme wird je Person veröffentlicht.",
    "Attendance at board meetings is disclosed per person.": "Die Teilnahme an Sitzungen wird je Person veröffentlicht.",
    "At least 30% women on boards in developed markets, 33% in the United Kingdom, one woman elsewhere, or the national best practice.":
        "Mindestens 30% Frauen im Board in entwickelten Märkten, 33% in Großbritannien, sonst eine Frau oder die nationale Best Practice.",
    "One share carries one vote. The board answers for unequal voting rights.": "Eine Aktie, eine Stimme. Das Board verantwortet ungleiche Stimmrechte.",
}  # fmt: skip


def _who(candidates: dict[str, list[str]], german: bool) -> str:
    """The names by the years they share: "2025 and 2026: A, B; 2026: C"."""
    years: defaultdict[str, list[str]] = defaultdict(list)
    for day, names in candidates.items():
        for name in names:
            if day[:4] not in years[name]:
                years[name].append(day[:4])
    same: defaultdict[tuple[str, ...], list[str]] = defaultdict(list)
    for name, when in sorted(years.items()):
        same[tuple(when)].append(name)
    joined = " und " if german else " and "
    return "; ".join(f"{joined.join(when)}: {', '.join(names)}" for when, names in sorted(same.items(), key=lambda e: (-len(e[0]), e[0])))


def _reason(summary: dict[str, Any], german: bool) -> list[str]:
    """An executive summary of one reason: how often it was given, by company, for whom, our rule and the years."""
    given, side = summary["reason"], 0 if german else 1
    reason, of = REASONS[given["reason"]][side], "von" if german else "of"
    about = ", ".join(SUBJECTS[s][side] for s in SUBJECTS if s in given["subjects"])
    unsaid = given["without_published_reason"]
    items, explained = counted(given["items"], given["reason"]), counted(given["with_published_reason"], "with_published_reason")
    more = counted(unsaid, "without_published_reason")
    if german:
        said = f"**{items} von {explained} begründeten Stimmen gegen das Management nennen {reason} als Grund** (Thema: {about})."
        gap = f" Für {more} weitere {'ist' if unsaid == 1 else 'Stimmen ist'} kein Grund gespeichert." if unsaid else ""
    else:
        said = f"**{items} of {explained} votes against management with a stored reason name {reason}** (subject: {about})."
        gap = f" No reason is stored for {more} more." if unsaid else ""
    text = [said + gap]
    tables = {t["heading"]: _markdown(t, of, given["reason"]) for t in _tables(given, german)}
    comparison, trend = ("Vergleich", "Entwicklung") if german else ("Comparison", "Trend")
    if comparison in tables:
        text += [f"## {comparison}", tables[comparison], "## Wen es betrifft" if german else "## Who it concerns",
                 "\n".join(_concerned(c, german) for c in _ranked(given) if c["items"])]
    if rules := given["guidelines"]:
        text += ["## Unsere Regel" if german else "## Our rule", "\n".join(f"- {_EXPECTED.get(r, r) if german else r}" for r in rules)]
    return text + ([f"## {trend}", tables[trend]] if trend in tables else [])


def _ranked(given: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(given["companies"], key=lambda c: (-c["items"], c["company"]))


def _tables(given: dict[str, Any], german: bool) -> list[dict[str, Any]]:
    """The reason by company and by year, as `answer_charts` draws them: with a reason, and naming this one."""
    named = REASONS[given["reason"]][0 if german else 1]
    counted = ("Gegen das Management", "Stimmen", "Davon begründet") if german else ("Against management", "Votes", "With a reason")
    columns = [*counted, named[0].upper() + named[1:]]

    def rows(some: list[tuple[str, dict[str, Any]]]) -> list[list[Any]]:
        return [[label, *(c[key] for key in ("against_management", "votes", "with_published_reason", "items"))] for label, c in some]

    companies = rows([(c["company"], c) for c in _ranked(given)]) if given["items"] else []
    years = rows([(y, c) for y, c in given["by_year"].items() if c["with_published_reason"]])
    return [{"heading": heading, "kind": kind, "columns": [label, *columns], "rows": found, "plotted": [3, 4]}
            for heading, kind, label, found, least in (
                ("Vergleich" if german else "Comparison", "bar", "Unternehmen" if german else "Company", companies, 1),
                ("Entwicklung" if german else "Trend", "column", "Jahr" if german else "Year", years, 2))
            if len(found) >= least]


def _markdown(table: dict[str, Any], of: str, reason: str) -> str:
    """The table with "23 of 35" in one column."""
    head = [c for i, c in enumerate(table["columns"]) if i != 2]
    rows = []
    for label, against, votes, explained, items in table["rows"]:
        rows.append([label, _pair(label, against, votes, of), counted(explained, f"{label}: with_published_reason"), counted(items, f"{label}: {reason}")])
    return "\n".join(f"| {' | '.join(map(str, row))} |" for row in (head, ["---"] * len(head), *rows))


def report(question: str, result: dict[str, Any]) -> dict[str, Any] | None:
    """The language, the charts and the companies of an answer about votes, for the chat and the files. The chat shows the
    Proxy Desk's own view of each of these companies below the answer."""
    summary, german = result["summary"], language(question) == "German"
    given = summary.get("reason")
    charts = [t for t in _tables(given, german) if len(t["rows"]) > 1] if given and given["against_management"] else []
    if reasons := _reasons_table(summary, german):
        charts.append(reasons)
    if not charts:
        return None
    companies = (summary.get("reasons") or {}).get("companies")
    return {"language": "de" if german else "en", "charts": charts, **({"companies": companies} if companies else {})}


def _reasons_table(summary: dict[str, Any], german: bool) -> dict[str, Any] | None:
    """Every reason with how many votes against name it, how many name nothing else, and both by company in the columns after."""
    named = summary.get("reasons")
    if not named or not named["rows"]:
        return None
    companies = named["companies"] if len(named["companies"]) > 1 else []
    rows = [[reason_name(r["section"], german), r["votes"], r["alone"], *(r["companies"].get(c, 0) for c in companies)] for r in named["rows"][:REASONS_SHOWN]]
    return {"heading": "Gründe der Gegenstimmen" if german else "Reasons for votes against", "kind": "bar",
            "columns": [*(("Grund", "Stimmen", "Einziger Grund") if german else ("Reason", "Votes", "Only reason")), *companies], "rows": rows, "plotted": [1, 2], "separate": True}


def _reasons_section(summary: dict[str, Any], german: bool) -> list[str]:
    """How often each reason led to a vote against, as a table under its own heading, and what the counts leave out."""
    if (table := _reasons_table(summary, german)) is None:
        return []
    named = summary["reasons"]
    more, unsaid, unclear = len(named["rows"]) - REASONS_SHOWN, named["without_published_reason"], named["without_section"]
    against, unsaid_said, unclear_said = counted(named["against_management"], "against_management"), counted(unsaid, "no_reason"), counted(unclear, "no_section")
    if german:
        note = [f"Gezählt sind alle {against} Stimmen gegen das Management in dieser Auswahl. Eine Stimme kann mehrere Gründe nennen."]
        note += [f"Ohne gespeicherten Grund: {unsaid_said}."] if unsaid else []
        note += [f"Mit einem Grund, der keine unserer Regeln nennt: {unclear_said}."] if unclear else []
        note += [f"{more} seltenere Gründe sind nicht gezeigt."] if more > 0 else []
    else:
        note = [f"All {against} votes against management in this selection are counted. A vote can name several reasons."]
        note += [f"No stored reason: {unsaid_said}."] if unsaid else []
        note += [f"A reason that names none of our rules: {unclear_said}."] if unclear else []
        note += [f"{more} rarer reasons are not shown."] if more > 0 else []
    companies = table["columns"][3:]
    rows = [[row[0], counted(row[1], r["section"]), counted(row[2], f"{r['section']}: only_reason"),
             *(counted(n, f"{company}: {r['section']}") for company, n in zip(companies, row[3:], strict=True))]
            for r, row in zip(named["rows"], table["rows"], strict=False)]
    lines = [table["columns"], ["---"] * len(table["columns"]), *rows]
    return [f"## {table['heading']}", "\n".join(f"| {' | '.join(map(str, row))} |" for row in lines), " ".join(note)]


def _concerned(company: dict[str, Any], german: bool) -> str:
    name = company["company"]
    parts = ", ".join(f"{_PARTS[p][0 if german else 1]} {counted(n, f'{name}: part_{p}')}" for p, n in company["parts"].items() if p in _PARTS)
    return f"- **{name}**{f' ({parts})' if parts else ''}: {_who(company['candidates'], german)}"


def _headline(result: dict[str, Any], german: bool) -> str:
    summary, category = result["summary"], (result.get("scope") or {}).get("category")
    category = _CATEGORIES.get((category or "").strip().casefold(), (category, category))[0 if german else 1]
    items, against = counted(summary["total_items"], "votes"), counted(summary["against_management_count"], "against_management")
    meetings, pct = counted(summary["meetings_count"], "meetings"), counted(_pct(summary["against_management_pct"], german), "against_share")
    first, last = summary.get("first_meeting"), summary.get("last_meeting")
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


def _pair(about: str, against: int, votes: int, of: str) -> str:
    """"3 of 24": the votes against management and all votes on what `about` names."""
    return f"{counted(against, f'{about}: against_management')} {of} {counted(votes, f'{about}: votes')}"


def _companies(summary: dict[str, Any], german: bool) -> list[str]:
    """One line per company: its total, then each subject. Nothing when the read covers too many companies."""
    of = "von" if german else "of"
    subjects: defaultdict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in summary.get("by_subject") or []:
        subjects[row["company"]][row["subject"]] = row
    lines = []
    for company, found in subjects.items():
        against, items = (sum(r[key] for r in found.values()) for key in ("against_management", "items"))
        parts = [f"{names[0 if german else 1]} {_pair(f'{company}: {s}', found[s]['against_management'], found[s]['items'], of)}"
                 for s, names in SUBJECTS.items() if s in found]
        lines.append(f"- **{company}**: {_pair(company, against, items, of)} {'gegen das Management' if german else 'against management'} ({', '.join(parts)})")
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
    text = with_figures(question, result)
    return text and plain(text)


def with_figures(question: str, result: dict[str, Any]) -> str | None:
    """`sentence` with the figure behind each number (`counted`), for the audit trail."""
    summary = result["summary"]
    german = language(question) == "German"
    if summary.get("reason") and summary["reason"]["against_management"]:
        parts = _reason(summary, german)
    elif not summary.get("total_items"):
        return None
    else:
        parts = [_headline(result, german), "\n".join(_companies(summary, german)), _supported(summary, german)]
    parts += _reasons_section(summary, german)
    if absent := [c["query"] for c in (result.get("scope") or {}).get("companies") or [] if not c["meetings"]]:
        parts.append(("Keine Stimmen gefunden für: " if german else "No votes found for: ") + ", ".join(absent) + ".")
    if n := summary.get("not_governance_count"):
        parts.append(f"Nicht mitgezählt: {n} {'Aktionärsantrag zu einem anderen Thema' if n == 1 else 'Aktionärsanträge zu anderen Themen'}, etwa KI-Berichte oder Kinderschutz." if german
                     else f"Not counted: {n} shareholder proposal{'' if n == 1 else 's'} on other matters, such as reports on AI or child safety.")
    return "\n\n".join(p for p in parts if p)
