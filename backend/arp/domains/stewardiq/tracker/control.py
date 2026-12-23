"""The check of the control: read the calendar and the tracker, then send the reminders that are due.

A reminder goes out only when both were read in the same check; else a tracker that is down would look like missing entries.
Each mail is written down before it is sent, so that a worker that stops in between does not send it a second time."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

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
    return Known(ours, store.entries(), store.settings().team, store.last_check().own_domain)


def run_check(settings: Settings, store: TrackerStore, mailbox: Outlook | None = None, tracker: Aladdin | None = None, on: date | None = None) -> None:
    on, mailbox, tracker = on or datetime.now(UTC).date(), mailbox or Outlook(settings), tracker or Aladdin(settings)
    store.note_check(started_at=now_iso(), own_domain=(settings.outlook_mailbox or "").rpartition("@")[2].lower())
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


def _remind(settings: Settings, store: TrackerStore, mailbox: Outlook, on: date) -> None:
    rules = store.settings()
    if not rules.reminders_on or on.weekday() >= SATURDAY:
        return
    meetings = store.meetings()
    ours = known(store, meetings)
    for key, j in judged(meetings, ours, on).items():
        due = next_step(j.meeting, rules.escalate_after)
        lead = member(rules.team, j.lead)
        if j.state != "missing" or not due or due.on > on or not lead:
            continue
        mail = _mail(j, due.step, lead, settings)
        if mail and _claim(store, key, due.step, mail.to, rules, on):
            _send(store, key, mailbox, mail)


def _claim(store: TrackerStore, key: str, step: int, to: str, rules: ControlSettings, on: date) -> bool:
    """Writes the mail down, unless another check did or somebody settled the meeting meanwhile."""
    claimed = []

    def claim(m: Meeting) -> None:
        due = next_step(m, rules.escalate_after)
        if m.entry_id or m.dismissed or not due or due.step != step or due.on > on:
            return
        m.reminders = [*(r for r in m.reminders if r.state != "failed"), Reminder(step=step, at=f"{on}T{now_iso()[11:]}", to=to, state="sending")]
        claimed.append(True)

    store.change(key, claim)
    return bool(claimed)


def _send(store: TrackerStore, key: str, mailbox: Outlook, mail: Mail) -> None:
    try:
        mailbox.send(mail)
        state = "sent"
    except RemoteError as exc:
        logger.warning("A reminder of the tracker control was not sent: %s", exc)
        state = "failed"  # the next check tries again

    def note(m: Meeting) -> None:
        m.reminders[-1].state = state

    store.change(key, note)


def _mail(j: Judged, step: int, lead: TeamMember, settings: Settings) -> Mail | None:
    """None when the line manager is not known; the page then says so."""
    event = j.meeting.event
    held = f"{date.fromisoformat(event.day):%d %B %Y}".lstrip("0")
    link = f"\n\nOpen it in ARP: {settings.app_url.rstrip('/')}/#/stewardiq/tracker" if settings.app_url else ""
    if step <= len(REMINDERS):
        last = " This is the last reminder before your line manager is told." if step == len(REMINDERS) else ""
        return Mail(to=lead.email, subject=f"Reminder {step} of {len(REMINDERS)}: engagement of {held} is not in Aladdin", text=(
            f"Hello {lead.name},\n\nthe engagement meeting \"{event.title}\" on {held} has no entry in Aladdin Research yet. "
            f"Please enter it, or say in ARP that it was not an engagement.{last}{link}\n\nThis message was sent automatically by ARP."))
    if not lead.manager_email:
        return None
    return Mail(to=lead.manager_email, cc=[lead.email], subject=f"Engagement of {held} is still not in Aladdin", text=(
        f"Hello {lead.manager_name or 'colleague'},\n\nthe engagement meeting \"{event.title}\" on {held}, led by {lead.name}, has no entry in "
        f"Aladdin Research. {lead.name} has had {len(REMINDERS)} reminders.{link}\n\nThis message was sent automatically by ARP."))
