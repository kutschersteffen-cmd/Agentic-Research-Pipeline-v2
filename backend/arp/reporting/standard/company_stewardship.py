"""The Stewardship page of a company, or one contact, as a file (spec company-stewardship-page, slice 3). The texts are
written as sentences, because the shared tables cut long cells; only the votes are a table."""

from __future__ import annotations

from datetime import date

from arp.reporting.standard.content import Label, Quoted, ReportContent, Section, Sentence, Table, said
from arp.schemas.war_room import CompanyStewardship, IssuerMeeting, StewardshipContact, StewardshipEngagement

FIRST_DAY = "2024-01-01"  # as the page: the contacts since then
OWN_VOTES = "vds"
KINDS = {"call": "Call", "meeting": "Meeting", "letter": "Letter", "email": "E-mail", "shareholder_meeting": "Shareholder meeting", "other": "Other contact"}
SENT_TEXT = {"letter": "Text of the letter", "email": "Text of the e-mail", "shareholder_meeting": "Our statement"}


def _day(iso: str) -> str:
    """`24 Sep 2026`; a target date is free text, so what is no date stays as it is."""
    try:
        day = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{day.day} {day:%b %Y}"


def _lines(text: str | None, label: str = "") -> tuple[Sentence, ...]:
    """One sentence per line of a stored text, the first one after its label."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return tuple(said(Label(f"{label}: " if label and i == 0 else ""), Quoted(line, "stored text")) for i, line in enumerate(lines))


def _with_due(text: str, due: str | None) -> str:
    return f"{text} (due {_day(due)})" if due else text


def _names(c: StewardshipContact) -> tuple[Sentence, ...]:
    people = (("With", c.with_whom), ("Our side", c.our_side), ("Written by", c.logged_by))
    return _lines(". ".join(f"{label}: {who}" for label, who in people if who))


def _heading(c: StewardshipContact) -> str:
    return ", ".join(filter(None, (KINDS[c.kind], c.date and _day(c.date))))


def _engagement(e: StewardshipEngagement) -> Section:
    lines: list[Sentence] = []
    for o in e.objectives:
        lines += [*(_lines(o.description, "Objective") or (said("Objective: No text stored"),)),
                  *_lines(o.target_date and _day(o.target_date), "Target date"), *_lines(o.measured_by, "Measured by")]
    reached = [f"{s.name} {_day(s.date)}" for s in e.steps if s.date]
    lines += [*_lines(None if e.objectives else "No objective yet"), *_lines(e.lead, "Lead"), *_lines(e.step, "Step"), *_lines(", ".join(reached), "Reached")]
    if e.next_step:
        lines += _lines(_with_due(e.next_step.text, e.next_step.due), "Next step")
    for p in e.promises:
        lines += _lines(_with_due(p.text, p.due), f"Promised on {_day(p.made_at)}" if p.made_at else "Promised")
    return Section(e.theme, tuple(lines))


def _interactions(contacts: list[StewardshipContact], names: bool) -> list[Section]:
    """One section per contact, so that a slide holds one and a text can be skimmed by its headings."""
    since = [c for c in contacts if (c.date or "") >= FIRST_DAY]
    count = said(Label(str(len(since))), " contact." if len(since) == 1 else " contacts, the newest first.") if since else said("None yet.")
    return [Section("Interactions since 2024", (count,)), *(
        Section(_heading(c), (*_lines(c.title), *_lines(c.summary), *_lines(c.theme, "Theme"), *_lines(c.step_after, "Step after"), *(_names(c) if names else ())))
        for c in since)]


def _votes(meetings: list[IssuerMeeting]) -> Section:
    rows = tuple(
        (Label(_day(m.meeting_date) if m.meeting_date else "No date"), Label(i.item_number or ""), Quoted(i.description or "", "item"),
         Label((i.management_recommendation or "").lower()), Label(i.vote.lower().replace("_", " ")), Quoted(i.rationale or "", "reason"))
        for m in meetings if m.source == OWN_VOTES for i in m.items if i.vote)
    if not rows:
        return Section("Our votes", (said("None yet."),))
    return Section("Our votes", table=Table(("Meeting", "Item", "Resolution", "Management", "Our vote", "Our reason"), rows, widths=(0.85, 0.45, 2.0, 0.95, 0.65, 1.1)))


def _subtitle(text: str, simulated: bool) -> str:
    return f"{text}. Some entries are example data." if simulated else text


def page_content(name: str, page: CompanyStewardship, meetings: list[IssuerMeeting], parts: set[str]) -> ReportContent:
    sections: list[Section] = []
    if "objectives" in parts:
        sections += [_engagement(e) for e in page.engagements if e.open] or [Section("Objectives", (said("None yet."),))]
    if "interactions" in parts:
        sections += _interactions(page.contacts, "names" in parts)
    if "votes" in parts:
        sections.append(_votes(meetings))
    simulated = any(row.simulated for row in (*page.engagements, *page.contacts))
    return ReportContent(name, _subtitle("Stewardship", simulated), date.today(), tuple(sections), running_text=True)


def _discussed(c: StewardshipContact) -> list[Section]:
    lines: list[Sentence] = []
    for p in c.points:
        lines += [*_lines(p.question, "Question"), *_lines(p.answer or "Not answered", "Answer")]
    sent = _lines(c.sent_text)
    return [*([Section("Points discussed", tuple(lines))] if lines else []), *([Section(SENT_TEXT.get(c.kind, "Text"), sent)] if sent else [])]


def _followed(c: StewardshipContact, page: CompanyStewardship) -> Section:
    engagement = next(e for e in page.engagements if e.engagement_id == c.engagement_id)
    lines = [*_lines(c.step_after and (f"{c.step_before}, now {c.step_after}" if c.step_before else c.step_after), "Step")]
    for p in engagement.promises:
        if p.contact_id == c.contact_id:
            lines += _lines(_with_due(p.text, p.due), "Promise")
    later = page.contacts[: page.contacts.index(c)]  # they come newest first
    if following := next((x for x in reversed(later) if x.engagement_id == c.engagement_id), None):
        lines += _lines(following.title or following.summary or KINDS[following.kind], f"Next contact, {_heading(following)}")
    return Section("What followed", tuple(lines) or (said("Nothing yet."),))


def contact_content(name: str, page: CompanyStewardship, contact: StewardshipContact, parts: set[str]) -> ReportContent:
    about = (*_lines(contact.title), *_lines(contact.summary), *_lines(contact.theme, "Theme"), *(_names(contact) if "names" in parts else ()))
    sections = [Section(_heading(contact), about)]
    if "points" in parts:
        sections += _discussed(contact)
    if "followed" in parts:
        sections.append(_followed(contact, page))
    if "notes" in parts:
        sections.append(Section("Internal notes", _lines(contact.notes) or (said("None stored."),)))
    return ReportContent(name, _subtitle("Contact", contact.simulated), date.today(), tuple(sections), running_text=True)
