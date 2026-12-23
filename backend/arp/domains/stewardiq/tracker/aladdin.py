"""The engagement tracker: BlackRock Aladdin, read and written through its Investment Research APIs.

The paths and fields are those of the API descriptions BlackRock publishes with its SDK
(github.com/blackrock/aladdinsdk-plugin-builder, resources/swagger_plugin_bundles/investment_research):
- `research_notes` = ResearchNoteAPI v2, POST /researchNotes:filter, GET /researchNote/{id}, POST /researchNote
- `engagements`    = EngagementAPI v1,   POST /historicalEngagements:search, POST /engagement
`ARP_ALADDIN_API` says which of the two holds the entries. Both are marked alpha, so only the two classes below name fields.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict

from arp.config import Settings
from arp.domains.stewardiq.tracker.outlook import Person
from arp.domains.stewardiq.tracker.remote import Login, Remote, RemoteError

NEEDED = ("aladdin_url", "aladdin_api_key")
PAGE = 100
# The answers name no next page and may hold fewer rows than asked for, so an answer with one of these sizes may be cut.
_MAY_BE_CUT = {10, 20, 25, 50}


class Code(BaseModel):
    """What Aladdin calls a company."""

    kind: Literal["issuer", "assetId"]
    value: str


class Entry(BaseModel):
    """An engagement in the tracker. Its text stays in Aladdin."""

    model_config = ConfigDict(coerce_numbers_to_str=True)

    id: str
    subject: str
    author: str | None = None
    day: str
    day_of_meeting: bool  # False: only the day the entry was published is known
    codes: list[Code] = []  # of the companies it is about


class NewEntry(BaseModel):
    subject: str
    text: str
    day: date
    code: Code
    topics: list[str] = []
    ours: list[Person] = []
    others: list[Person] = []


class _ResearchNotes:
    path = "/api/investment-research/content/research-note/v2"
    scope = "investment_research.content.research_note.v2.ResearchNote"
    search, create, rows, one = "/researchNotes:filter", "/researchNote", "researchNotes", "researchNote"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def query(self, first: date, last: date) -> dict:
        return {"query": {"filterCriteria": self._settings.aladdin_filter, "dateRange": _range(first, last)}, "pageSize": PAGE}

    def by_id(self, entry_id: str) -> tuple[str, str, dict | None]:
        return "GET", f"/researchNote/{quote(entry_id, safe='')}", None

    def entry(self, raw: dict) -> Entry:
        field = self._settings.aladdin_date_field
        held = field and ((raw.get("customFields") or {}).get(field) or {}).get("fieldDate")
        return Entry(id=raw["id"], subject=raw.get("subject") or "Without a title", author=raw.get("author"), day=_day(held or raw["publishTime"]),
                     day_of_meeting=bool(held), codes=[c for e in raw.get("entities") or [] for c in _codes(e)])

    def body(self, new: NewEntry) -> dict:
        s = self._settings
        dated = {"customFields": {s.aladdin_date_field: {"fieldDate": new.day.isoformat()}}} if s.aladdin_date_field else {}
        template = {"templateId": s.aladdin_template_id, "templateVersion": s.aladdin_template_version} if s.aladdin_template_id else {}
        category = {"noteCategory": s.aladdin_category} if s.aladdin_category else {}
        return {"subject": new.subject, "note": new.text, "keywords": new.topics, "entities": [{new.code.kind: new.code.value}],
                "selectedPermissionGroups": s.aladdin_permission_groups, **category, **template, **dated}


class _Engagements:
    path = "/api/investment-research/content/engagement/v1"
    scope = "investment_research.content.engagement.v1.Engagement"
    search, create, rows, one = "/historicalEngagements:search", "/engagement", "engagements", "engagement"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def query(self, first: date, last: date) -> dict:
        return {"engagementDateRange": _range(first, last), "filterCriteria": self._settings.aladdin_filter, "pageSize": PAGE}

    def by_id(self, entry_id: str) -> tuple[str, str, dict | None]:
        first, last = date(2000, 1, 1), datetime.now(UTC).date()
        return "POST", self.search, {"engagementDateRange": _range(first, last), "filterCriteria": ['engagement.id:"' + entry_id.replace('"', '') + '"'], "pageSize": 1}

    def entry(self, raw: dict) -> Entry:
        held = raw.get("engagementDate")
        return Entry(id=raw["id"], subject=raw.get("subject") or "Without a title", author=raw.get("author"), day=_day(held or raw["publishTime"]),
                     day_of_meeting=bool(held), codes=_codes(raw.get("entity") or {}))

    def body(self, new: NewEntry) -> dict:
        s = self._settings
        return {"subject": new.subject, "internalNote": new.text, "engagementDate": new.day.isoformat(), "entity": {new.code.kind: new.code.value}, "state": "STATE_PUBLISH",
                "engagementTopics": [{"engagementTopic": t} for t in new.topics], "internalAttendees": [p.name for p in new.ours],
                "externalAttendees": [p.name for p in new.others], "selectedPermissionGroups": s.aladdin_permission_groups,
                **({"category": s.aladdin_category} if s.aladdin_category else {}), **({"templateName": s.aladdin_template_id} if s.aladdin_template_id else {})}


def _day(value: str) -> str:
    """The day of an ISO 8601 date or time; everything after this compares and counts days."""
    return date.fromisoformat(value[:10]).isoformat()


def _range(first: date, last: date) -> dict:
    return {"startDate": first.isoformat(), "endDate": last.isoformat()}


def _codes(entity: dict) -> list[Code]:
    return [Code(kind=k, value=str(entity[k])) for k in ("issuer", "assetId") if entity.get(k)]


class Aladdin:
    def __init__(self, settings: Settings, remote: Remote | None = None) -> None:
        self._remote = remote or Remote("Aladdin")
        self._settings = settings
        self._api = _Engagements(settings) if settings.aladdin_api == "engagements" else _ResearchNotes(settings)
        self._base = (settings.aladdin_url or "").rstrip("/")
        self._tokens: dict[str, str] = {}

    def _call(self, method: str, path: str, body: dict | None, right: str = "read") -> dict:
        s = self._settings
        headers = {"VND.com.blackrock.API-Key": s.aladdin_api_key or "", "VND.com.blackrock.Request-ID": str(uuid.uuid4()),
                   "VND.com.blackrock.Origin-Timestamp": datetime.now(UTC).replace(microsecond=0).isoformat()}
        auth = None
        if s.aladdin_client_id:
            headers["Authorization"] = f"Bearer {self._token(right)}"
        elif s.aladdin_username:
            auth = (s.aladdin_username, s.aladdin_password or "")
        return self._remote.call(method, f"{self._base}{self._api.path}{path}", headers=headers, json=body, **({"auth": auth} if auth else {}))

    def _token(self, right: str) -> str:
        if right not in self._tokens:
            s = self._settings
            url = s.aladdin_token_url or f"{self._base}/api/oauth2/default/v1/token"
            self._tokens[right] = self._remote.token(Login(url, s.aladdin_client_id or "", s.aladdin_client_secret or "", f"{self._api.scope}:{right}"))
        return self._tokens[right]

    def _entry(self, raw: dict) -> Entry:
        try:
            return self._api.entry(raw)
        except (KeyError, TypeError, AttributeError, ValueError):  # a ValidationError is a ValueError
            raise RemoteError("Aladdin sent an entry without an id or with a date that is not written like 2026-12-31.") from None

    def entries(self, first: date, last: date) -> list[Entry]:
        """All entries of these days, or an error: a cut answer would make meetings look forgotten, so a span whose answer may be
        cut is read again in halves, down to a single day."""
        rows = self._call("POST", self._api.search, self._api.query(first, last)).get(self._api.rows) or []
        if len(rows) >= PAGE and first == last:
            raise RemoteError(f"Aladdin has more than {PAGE} entries on {first}, so the list may be incomplete. Set ARP_ALADDIN_FILTER.")
        if first < last and (len(rows) >= PAGE or len(rows) in _MAY_BE_CUT):
            middle = first + (last - first) // 2
            return list({e.id: e for e in [*self.entries(first, middle), *self.entries(middle + timedelta(days=1), last)]}.values())
        return [self._entry(raw) for raw in rows]

    def entry(self, entry_id: str) -> Entry | None:
        try:
            body = self._call(*self._api.by_id(entry_id))
        except RemoteError as exc:
            if exc.status == 404:
                return None
            raise
        raw = next(iter(body[self._api.rows]), None) if body.get(self._api.rows) is not None else body.get(self._api.one, body)
        return self._entry(raw) if raw else None

    def create(self, new: NewEntry) -> str:
        """Creates the entry and gives its id."""
        body = self._call("POST", self._api.create, self._api.body(new), "write")
        entry_id = body.get(self._api.one, body).get("id")
        if not entry_id:
            raise RemoteError("Aladdin took the entry but gave no id.")
        return str(entry_id)
