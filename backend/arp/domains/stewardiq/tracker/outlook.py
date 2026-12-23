"""The watched mailbox in Outlook, through Microsoft Graph with an app sign-in (client credentials).

GET  /users/<mailbox>/calendar/calendarView   needs the application permission Calendars.Read
POST /users/<sender>/sendMail                 needs Mail.Send
Both can be limited to these mailboxes in Exchange Online (RBAC for Applications); docs/OUTLOOK_ALADDIN.md says how.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import NamedTuple
from urllib.parse import quote, urlsplit

from pydantic import BaseModel

from arp.config import Settings
from arp.domains.stewardiq.tracker.remote import Login, Remote, RemoteError

NEEDED = ("outlook_tenant_id", "outlook_client_id", "outlook_client_secret", "outlook_mailbox")
FIELDS = "id,subject,start,end,isCancelled,sensitivity,organizer,attendees,webLink"
MAX_PAGES = 100
_PRIVATE = {"personal", "private", "confidential"}


class Person(BaseModel):
    name: str
    email: str


class Event(BaseModel):
    id: str
    day: str
    start: str  # UTC, ISO 8601
    end: str
    title: str
    people: list[Person]  # the organiser first
    web_link: str | None = None


class CalendarRead(NamedTuple):
    events: list[Event]
    withdrawn: list[str]  # the ids of cancelled and private ones; nothing else of them is kept


class Mail(BaseModel):
    to: str
    cc: list[str] = []
    subject: str
    text: str


class Outlook:
    def __init__(self, settings: Settings, remote: Remote | None = None) -> None:
        self._remote = remote or Remote("Outlook")
        self._base = settings.outlook_graph_url.rstrip("/")
        self._mailbox = settings.outlook_mailbox or ""
        self._sender = settings.outlook_sender or self._mailbox
        host = f"{urlsplit(self._base).scheme}://{urlsplit(self._base).netloc}"
        self._login = Login(f"{settings.outlook_login_url.rstrip('/')}/{settings.outlook_tenant_id}/oauth2/v2.0/token",
                            settings.outlook_client_id or "", settings.outlook_client_secret or "", f"{host}/.default")
        self._headers: dict[str, str] = {}

    def _call(self, method: str, url: str, **kwargs) -> dict:
        if not self._headers:
            self._headers = {"Authorization": f"Bearer {self._remote.token(self._login)}"}
        return self._remote.call(method, url, headers={**self._headers, "Prefer": 'IdType="ImmutableId"'}, **kwargs)

    def events(self, first: date, last: date) -> CalendarRead:
        """Every meeting from `first` to `last`, each date of a series by itself."""
        url = f"{self._base}/users/{quote(self._mailbox)}/calendar/calendarView"
        params = {"startDateTime": f"{first}T00:00:00Z", "endDateTime": f"{last + timedelta(days=1)}T00:00:00Z", "$top": "100", "$select": FIELDS}
        read = CalendarRead([], [])
        for _ in range(MAX_PAGES):
            page = self._call("GET", url, params=params)
            for raw in page.get("value", []):
                if raw.get("isCancelled") or raw.get("sensitivity") in _PRIVATE:
                    read.withdrawn.append(raw.get("id") or "")
                else:
                    read.events.append(_event(raw))
            url, params = page.get("@odata.nextLink"), None  # the link holds the parameters
            if not url:
                return read
            if urlsplit(url).netloc != urlsplit(self._base).netloc:  # the token goes to no other host
                raise RemoteError("Outlook named another address for the next page.")
        raise RemoteError("The calendar has too many entries to read.")

    def send(self, mail: Mail) -> None:
        message = {"subject": mail.subject, "body": {"contentType": "Text", "content": mail.text},
                   "toRecipients": [_address(mail.to)], "ccRecipients": [_address(a) for a in mail.cc]}
        self._call("POST", f"{self._base}/users/{quote(self._sender)}/sendMail", json={"message": message})


def _address(email: str) -> dict:
    return {"emailAddress": {"address": email}}


def _person(raw: dict | None) -> Person | None:
    address = (raw or {}).get("emailAddress") or {}
    if not (address.get("name") or address.get("address")):
        return None
    return Person(name=address.get("name") or address["address"], email=(address.get("address") or "").lower())


def _event(raw: dict) -> Event:
    try:
        start, end = (datetime.fromisoformat(raw[side]["dateTime"][:19]).isoformat() for side in ("start", "end"))
        people = [p for p in (_person(raw.get("organizer")), *map(_person, raw.get("attendees") or [])) if p]
        return Event(id=raw["id"], day=start[:10], start=f"{start}Z", end=f"{end}Z", title=(raw.get("subject") or "Meeting").strip() or "Meeting",
                     people=list({(p.email or p.name): p for p in reversed(people)}.values())[::-1], web_link=raw.get("webLink"))
    except (KeyError, TypeError, AttributeError, ValueError):  # a ValidationError is a ValueError
        raise RemoteError("Outlook sent a calendar entry without an id or a time.") from None
