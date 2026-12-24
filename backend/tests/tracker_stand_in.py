"""Outlook and Aladdin as small stand-ins for the tracker control, with the paths and fields of Microsoft Graph and of the API
descriptions BlackRock publishes. Tests call it in the process. To try the page by hand:

    uvicorn tests.tracker_stand_in:example --port 8099
    ARP_OUTLOOK_GRAPH_URL=http://127.0.0.1:8099/v1.0 ARP_OUTLOOK_LOGIN_URL=http://127.0.0.1:8099 ARP_ALADDIN_URL=http://127.0.0.1:8099 ...
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI, HTTPException, Request, Response

NOTES = "/api/investment-research/content/research-note/v2"
ENGAGEMENTS = "/api/investment-research/content/engagement/v1"


def event(uid: str, days: int, title: str, *people: str, **more) -> dict:
    """An entry of the calendar `days` from now; `people` are addresses, the organiser first."""
    day = (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%d")
    who = [{"emailAddress": {"name": p.partition("@")[0].replace(".", " ").title(), "address": p}} for p in people]
    return {"id": uid, "subject": title, "start": {"dateTime": f"{day}T13:00:00.0000000", "timeZone": "UTC"},
            "end": {"dateTime": f"{day}T14:00:00.0000000", "timeZone": "UTC"}, "isCancelled": False, "sensitivity": "normal",
            "organizer": who[0] if who else None, "attendees": who[1:], "webLink": "https://outlook.example/item", **more}


class StandIn:
    """What the two systems hold and what they were asked."""

    def __init__(self) -> None:
        self.events: list[dict] = []
        self.notes: list[dict] = []
        self.mails: list[dict] = []
        self.scopes: list[str] = []
        self.requests: list[Request] = []
        self.page = 2  # entries per page of the calendar
        self.cap = 100  # the most rows Aladdin gives at once
        self.down: set[str] = set()  # `outlook`, `mail`, `aladdin`, `create`
        self.refuses: set[str] = set()  # the same, with a clear no
        self.lost: set[str] = set()  # `mail`, `create`: done, but the answer does not arrive
        self.app = self._app()

    def client(self) -> httpx.Client:
        """Calls that go to the stand-in instead of the network."""
        from fastapi.testclient import TestClient

        return TestClient(self.app, base_url="https://stand.in")

    def _check(self, what: str) -> None:
        if what in self.down:
            raise HTTPException(500, "secret detail of the other side")
        if what in self.refuses:
            raise HTTPException(403)

    def _answer(self, what: str) -> None:
        if what in self.lost:
            raise HTTPException(504)

    def _app(self) -> FastAPI:
        app = FastAPI()

        async def token(request: Request) -> dict:
            form = dict(p.split("=", 1) for p in (await request.body()).decode().split("&"))
            if form.get("client_secret") != "right":
                raise HTTPException(401)
            self.scopes.append(form["scope"])
            return {"access_token": "t", "expires_in": 3600}

        app.post("/tenant/oauth2/v2.0/token")(token)
        app.post("/api/oauth2/default/v1/token")(token)
        app.get("/v1.0/users/{mailbox}/calendar/calendarView")(self._calendar)
        app.post("/v1.0/users/{mailbox}/sendMail")(self._mail)
        app.post(f"{NOTES}/researchNotes:filter")(self._filter)
        app.post(f"{ENGAGEMENTS}/historicalEngagements:search")(self._filter)
        app.post(f"{NOTES}/researchNote")(self._create)
        app.post(f"{ENGAGEMENTS}/engagement")(self._create)
        app.get(NOTES + "/researchNote/{note_id}")(self._one)
        return app

    async def _calendar(self, mailbox: str, request: Request, startDateTime: str = "", endDateTime: str = "", skip: int = 0) -> dict:
        self._check("outlook")
        self.requests.append(request)
        rows = [e for e in self.events if startDateTime[:19] <= e["start"]["dateTime"] < endDateTime[:19]]
        out: dict = {"value": rows[skip:skip + self.page]}
        if skip + self.page < len(rows):
            base = str(request.url).partition("?")[0]
            out["@odata.nextLink"] = f"{base}?startDateTime={startDateTime}&endDateTime={endDateTime}&skip={skip + self.page}"
        return out

    async def _mail(self, mailbox: str, request: Request) -> Response:
        self._check("mail")
        self.mails.append({"from": mailbox, **json.loads(await request.body())["message"]})
        self._answer("mail")
        return Response(status_code=202)

    async def _filter(self, request: Request) -> dict:
        self._check("aladdin")
        self.requests.append(request)
        body = json.loads(await request.body())
        span, rows = body.get("engagementDateRange"), "engagements"
        if not span:
            span, rows = body["query"]["dateRange"], "researchNotes"
        found = [n for n in self.notes if span["startDate"] <= (n.get("engagementDate") or n["publishTime"])[:10] <= span["endDate"]]
        return {rows: found[:min(body["pageSize"], self.cap)]}

    async def _create(self, request: Request) -> dict:
        self._check("create")
        self.requests.append(request)
        note = {**json.loads(await request.body()), "id": f"N-{len(self.notes) + 1}", "publishTime": datetime.now(UTC).isoformat()}
        self.notes.append(note)
        self._answer("create")
        return note

    async def _one(self, note_id: str) -> dict:
        found = next((n for n in self.notes if n["id"] == note_id), None)
        if not found:
            raise HTTPException(404)
        return found


def note(note_id: str, days: int, subject: str, **more) -> dict:
    return {"id": note_id, "subject": subject, "author": "S. Lead", "note": "The text stays in Aladdin.", "entities": [],
            "publishTime": (datetime.now(UTC) + timedelta(days=days)).isoformat(), **more}


def _example() -> StandIn:
    stand = StandIn()
    us, them = "stewardship@invest.example", "ir@company.example"
    stand.events = [
        event("e1", -23, "Heidelberg Materials: scope 3 target", us, them), event("e2", -9, "RWE, SBTi validation", us, them),
        event("e3", -3, "Engie yearly milestones", us, them), event("e4", -12, "Iberdrola follow-up", us, them),
        event("e5", -5, "Call on board independence", us, them), event("e6", -4, "Prepare SAP", us, "s.lead@invest.example"),
        event("e7", 6, "Schneider Electric, supply chain", us, them), event("e8", 15, "BASF pre-AGM call", us, them), event("e9", 27, "RWE and coalition partners", us, them),
        event("e10", -30, "DHL logistics emissions", us, them)]
    stand.notes = [note("RN-20417", -11, "Iberdrola: networks and remuneration", entities=[{"issuer": "IBERDR"}]),
                   note("RN-20398", -29, "DHL: ground fleet", entities=[{"issuer": "DHLG"}])]
    return stand


example = _example().app
