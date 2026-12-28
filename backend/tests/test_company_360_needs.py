"""Spec company-360, slice 4: the issuers of the Stewardship pane with their needs, and what the tracker holds of a company
(AC-76, AC-79, AC-80 to AC-82 as far as the API goes)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import event
from sqlalchemy.engine import Engine

from arp.db import table_versions
from arp.domains.stewardiq.tracker.outlook import CalendarRead, Event, Person
from arp.domains.stewardiq.tracker.store import TrackerStore
from tests.test_company_360 import get, own_meeting, promise, started  # noqa: F401
from tests.test_desk_engagements import call, one  # noqa: F401
from tests.test_engagement_list import ANALYST, VIEWER, _add, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _company, client, db, needs_pg  # noqa: F401

HEAD = {"Authorization": "Bearer t_monitor1"}
ON = datetime.now(UTC).date()


def needs(client, user=HEAD):  # noqa: F811
    r = client.get("/api/stewardship/issuer-needs", headers=user)
    assert r.status_code == 200, r.text
    return r.json()["issuers"]


def _held(dsn: str, company: str, *, name: str, day: int, who: tuple[str, ...] = (), key="e1") -> None:
    """A meeting of the watched calendar `day` days from today, with the company set by a person."""
    when = ON + timedelta(days=day)
    people = [Person(name=n, email=f"{n.lower().replace(' ', '.')}@company.example") for n in who]
    store = TrackerStore(dsn)
    store.put_events(CalendarRead(events=[Event(id=key, day=when.isoformat(), start=f"{when}T13:00:00Z", end=f"{when}T14:00:00Z", title=name,
                                                people=people, web_link="https://outlook.example/item")], withdrawn=[]),
                     ON - timedelta(days=30), ON)
    meeting = next(k for k, m in store.meetings().items() if m.event.id == key)

    def set_company(m):
        m.company_uuid, m.confirmed_by = company, "Someone"

    store.change(meeting, set_company)


@needs_pg
def test_the_pane_orders_issuers_by_needs_and_knows_their_stage(db, client, desk, call, one, x, y):  # noqa: F811  # AC-76
    started(db, one.id)
    promise(db, one.id, (ON - timedelta(days=10)).isoformat(), pid="p1")
    promise(db, one.id, (ON - timedelta(days=5)).isoformat(), pid="p2")
    _add(desk, y)
    z = _company(db, "Company Z", isin="DE000TEST0003")
    third = call("POST", status=201, company_uuid=z, purpose="change", goal="Set a target", theme_id="transition", until=(ON + timedelta(days=300)).isoformat(), lead="S. Lead")
    call("POST", f"/{third['engagement_id']}/escalate", step="escalation_to_chair", reason="No reply")
    by_name = {i["name"]: i for i in needs(client)}
    assert [i["name"] for i in needs(client)][0] == "Company X"
    assert (by_name["Company X"]["needs"], by_name["Company X"]["overdue"], by_name["Company X"]["engaged"]) == (2, 2, True)
    assert (by_name["Company Y"]["engaged"], by_name["Company Y"]["stage"], by_name["Company Y"]["needs"]) == (False, 1, 0)
    assert (by_name["Company Z"]["stage"], by_name["Company Z"]["needs"]) == (3, 0)


@needs_pg
def test_financed_emissions_are_null_without_the_right_to_read_holdings(db, client, desk, one, x):  # noqa: F811  # AC-79
    assert [i["financed_t"] for i in needs(client, VIEWER)] == [None]


@needs_pg
def test_a_missing_meeting_counts_as_a_need_and_shows_on_the_page(db, client, desk, one, x):  # noqa: F811  # AC-80
    started(db, one.id)
    _held(db, x, name="Call with IR", day=-3)
    assert get(client, x)["tracker"] == {"missing": [{"date": (ON - timedelta(days=3)).isoformat(), "title": "Call with IR"}], "upcoming": None}
    assert [(i["missing"], i["needs"]) for i in needs(client)] == [(1, 1)]


@needs_pg
def test_the_earliest_coming_meeting_is_planned_with_its_people(db, client, desk, one, x):  # noqa: F811  # AC-81
    _held(db, x, name="Strategy call", day=1, who=("Jane Roe",))
    upcoming = get(client, x)["tracker"]["upcoming"]
    assert (upcoming["title"], upcoming["people"], upcoming["date"], upcoming["web_link"]) == ("Strategy call", ["Jane Roe"], (ON + timedelta(days=1)).isoformat(), "https://outlook.example/item")


@needs_pg
def test_without_a_connection_the_tracker_has_nothing(db, client, desk, one, x):  # noqa: F811  # AC-82
    assert get(client, x)["tracker"] == {"missing": [], "upcoming": None}
    assert needs(client)[0]["missing"] == 0


def _statements(client) -> tuple[int, list]:  # noqa: F811
    """How many SQL statements one call of the pane makes, and what it answered."""
    seen: list[str] = []

    def count(conn, cursor, statement, *_):
        seen.append(statement)

    table_versions.forget()  # both counts start with nothing kept
    event.listen(Engine, "before_cursor_execute", count)
    try:
        answer = needs(client)
    finally:
        event.remove(Engine, "before_cursor_execute", count)
    return len(seen), answer


@needs_pg
def test_more_companies_with_topics_and_votes_do_not_mean_more_queries(db, client, desk, call, x):  # noqa: F811
    """The pane reads all companies together: the statements of one call are the same for 2 and for 6 companies with an open topic and a vote."""
    def add(first: int, last: int) -> None:
        for i in range(first, last):
            company = _company(db, f"Company {i}", isin=f"DE00TEST{i + 10:04d}")
            call("POST", status=201, company_uuid=company, purpose="change", goal="Link 20 % of pay to targets", theme_id="corporate_governance",
                 until=(ON + timedelta(days=300)).isoformat(), lead="S. Lead")
            own_meeting(db, company, meeting_id=f"V{company[:8]}", when=ON - timedelta(days=30))

    add(0, 2)
    few, answer = _statements(client)
    add(2, 6)
    many, more = _statements(client)
    assert (len(answer), len(more)) == (2, 6)
    assert many == few


@needs_pg
def test_listed_companies_without_an_open_topic_have_no_needs_and_no_error(db, client, desk, x, y):  # noqa: F811
    _add(desk, y)
    assert [(i["name"], i["engaged"], i["gaps"], i["needs"]) for i in needs(client)] == [("Company Y", False, 0, 0)]
