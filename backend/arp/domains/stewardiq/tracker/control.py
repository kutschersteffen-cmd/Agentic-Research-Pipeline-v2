"""The check of the control: read the calendar and the tracker, then send the reminders that are due.

A reminder goes out only when both were read in the same check; else a tracker that is down would look like missing entries.
Each mail is written down before it is sent, so that a worker that stops in between does not send it a second time."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

from arp.config import Settings
from arp.db.session import transaction
from arp.domains.stewardiq.desk.our_companies import our_companies
from arp.domains.stewardiq.tracker import aladdin, outlook
from arp.domains.stewardiq.tracker.aladdin import Aladdin
from arp.domains.stewardiq.tracker.meetings import (
    NEAR,
    REMINDERS,
    Judged,
    Known,
    Meeting,
    Reminder,
    TeamMember,
    domain_of,
    judged,
    member,
    next_step,
)
from arp.domains.stewardiq.tracker.outlook import Mail, Outlook
from arp.domains.stewardiq.tracker.remote import RemoteError
from arp.domains.stewardiq.tracker.store import ControlSettings, TrackerStore
from arp.schemas.common import now_iso

logger = logging.getLogger(__name__)

BACK, AHEAD = timedelta(days=60), timedelta(days=90)
SATURDAY = 5


def missing_settings(settings: Settings, needed: tuple[str, ...]) -> list[str]:
    return [f"ARP_{name.upper()}" for name in needed if not getattr(settings, name)]


def set_up(settings: Settings) -> bool:
    return not missing_settings(settings, outlook.NEEDED) and not missing_settings(settings, aladdin.NEEDED)


def known(store: TrackerStore, meetings: dict[str, Meeting]) -> Known:
    with transaction(store.dsn) as session:
        ours = our_companies(session, store.dsn, {m.company_uuid for m in meetings.values() if m.company_uuid})
    team = store.settings().team
    return Known(ours, store.entries(), team, {store.last_check().own_domain, *(domain_of(m.email) for m in team)} - {""})


def run_check(settings: Settings, store: TrackerStore, mailbox: Outlook | None = None, tracker: Aladdin | None = None, on: date | None = None) -> None:
    on, mailbox, tracker = on or datetime.now(UTC).date(), mailbox or Outlook(settings), tracker or Aladdin(settings)
    store.note_check(started_at=now_iso(), own_domain=domain_of(settings.outlook_mailbox or ""))
    calendar_read = _read(store, "outlook", lambda: store.put_events(mailbox.events(on - BACK, on + AHEAD), on - BACK, on))
    first = _first_day(store, on)
    tracker_read = _read(store, "aladdin", lambda: store.put_entries(tracker.entries(first, on), first))
    if calendar_read and tracker_read:
        _remind(settings, store, mailbox, on)
    store.note_check(finished_at=now_iso())


def _first_day(store: TrackerStore, on: date) -> date:
    """Far enough back for the entry of the oldest meeting that is still without one."""
    unsettled = (date.fromisoformat(m.event.day) for m in store.meetings().values() if not m.entry_id and not m.dismissed)
    return min([on - BACK, *unsettled]) - NEAR


def _read(store: TrackerStore, what: str, read) -> bool:
    before = getattr(store.last_check(), what)
    try:
        read()
    except RemoteError as exc:
        store.note_check(**{what: {"at": before.at, "error": str(exc)}})
        return False
    store.note_check(**{what: {"at": now_iso(), "error": None}})
    return True


class DueMail(NamedTuple):
    key: str
    judged: Judged
    step: int


def _remind(settings: Settings, store: TrackerStore, mailbox: Outlook, on: date) -> None:
    """One mail per lead, and one per lead to the line manager, however many meetings it is about."""
    rules = store.settings()
    if not rules.reminders_on or on.weekday() >= SATURDAY:
        return
    meetings = store.meetings()
    due: dict[tuple[str, bool], list[DueMail]] = defaultdict(list)
    for key, j in judged(meetings, known(store, meetings), on).items():
        lead = member(rules.team, j.lead)
        step = next_step(j.meeting, rules.escalate_after, lead.email) if lead else None
        if j.state == "missing" and step and step.on <= on:
            due[lead.name, step.step > len(REMINDERS)].append(DueMail(key, j, step.step))
    for (name, escalated), about in due.items():
        lead = member(rules.team, name)
        to = lead.manager_email if escalated else lead.email
        claimed = [d for d in about if to and _claim(store, d, lead, to, rules, on)]  # no address of the line manager: the page says so
        if claimed:
            _send(store, claimed, mailbox, (_to_manager if escalated else _to_lead)(claimed, lead, _link(settings)))


def _claim(store: TrackerStore, due: DueMail, lead: TeamMember, to: str, rules: ControlSettings, on: date) -> bool:
    """Writes the mail down, unless another check did or somebody settled the meeting meanwhile."""
    claimed = []

    def claim(m: Meeting) -> None:
        now_due = next_step(m, rules.escalate_after, lead.email)
        if m.entry_id or m.dismissed or not now_due or now_due.step != due.step or now_due.on > on:
            return
        m.reminders = [*(r for r in m.reminders if r.state != "failed"),
                       Reminder(step=due.step, at=f"{on}T{now_iso()[11:]}", to=to, lead=lead.email, state="sending")]
        claimed.append(True)

    store.change(due.key, claim)
    return bool(claimed)


def _send(store: TrackerStore, about: list[DueMail], mailbox: Outlook, mail: Mail) -> None:
    try:
        mailbox.send(mail)
        state = "sent"
    except RemoteError as exc:
        logger.warning("A reminder of the tracker control was not confirmed: %s", exc)
        if not exc.refused:
            return  # it may be out, so it stays `sending` and is not sent again
        state = "failed"  # the next check tries again

    def note(m: Meeting) -> None:
        m.reminders[-1].state = state

    for d in about:
        store.change(d.key, note)


# --- the words of the mails


def _held(d: DueMail) -> str:
    return f"{date.fromisoformat(d.judged.meeting.event.day):%d %B %Y}".lstrip("0")


def _link(settings: Settings) -> str:
    return (f"\n\nOpen it in ARP: {settings.app_url.rstrip('/')}/#/stewardiq/tracker" if settings.app_url else "") + "\n\nThis message was sent automatically by ARP."


def _to_lead(about: list[DueMail], lead: TeamMember, end: str) -> Mail:
    last = " This is the last reminder before your line manager is told." if len(about) == 1 else " After the third reminder your line manager is told."
    ask = "or say in ARP that it was not an engagement." + (last if any(d.step == len(REMINDERS) for d in about) else "")
    if len(about) == 1:
        [d] = about
        return Mail(to=lead.email, subject=f"Reminder {d.step} of {len(REMINDERS)}: engagement of {_held(d)} is not in Aladdin", text=(
            f"Hello {lead.name},\n\nthe engagement meeting \"{d.judged.meeting.event.title}\" on {_held(d)} has no entry in Aladdin Research yet. "
            f"Please enter it, {ask}{end}"))
    lines = "\n".join(f"- \"{d.judged.meeting.event.title}\" on {_held(d)} (reminder {d.step} of {len(REMINDERS)})" for d in about)
    return Mail(to=lead.email, subject=f"Reminder: {len(about)} engagements are not in Aladdin", text=(
        f"Hello {lead.name},\n\nthese engagement meetings have no entry in Aladdin Research yet:\n\n{lines}\n\nPlease enter each of them, {ask}{end}"))


def _to_manager(about: list[DueMail], lead: TeamMember, end: str) -> Mail:
    """Names only the reminders that are known to have reached the lead."""
    lines = "\n".join(f"- \"{d.judged.meeting.event.title}\" on {_held(d)}{_reminded(d, lead)}" for d in about)
    what = f"Engagement of {_held(about[0])} is" if len(about) == 1 else f"{len(about)} engagements are"
    return Mail(to=lead.manager_email, cc=[lead.email], subject=f"{what} still not in Aladdin", text=(
        f"Hello {lead.manager_name or 'colleague'},\n\nthese engagement meetings led by {lead.name} have no entry in Aladdin Research:\n\n{lines}{end}"))


def _reminded(d: DueMail, lead: TeamMember) -> str:
    sent = sum(r.lead == lead.email and r.state == "sent" for r in d.judged.meeting.reminders)
    return f" ({sent} {'reminder' if sent == 1 else 'reminders'} sent to {lead.name})" if sent else ""
