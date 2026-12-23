"""Spec engagement-desk, slice 1: the engagement list of a year, its file and what it says about each company."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from uuid import UUID

import pytest
from openpyxl import load_workbook

from arp.db.companies import merge
from arp.db.session import transaction
from arp.domains.stewardiq.desk.list_file import FileRow, Names, compare, read_file
from arp.domains.stewardiq.desk.lists import Change, DeskError, EngagementList, Entry, add
from arp.domains.stewardiq.desk.record import (
    CompanyRecord,
    Contact,
    Engagement,
    Objective,
    contacts_in,
    result_in,
    stage_of,
    state_in,
)
from arp.domains.stewardiq.desk.themes import theme_of
from tests.test_company_stewardship import _insert
from tests.test_stewardiq_war_room import REPO, _company, _engagement, _sql, client, db, needs_pg  # noqa: F401

DESK = "/api/engagement/desk/lists"
Y0 = datetime.now(UTC).year
ISIN_X, ISIN_Y = "DE000TEST0001", "DE000TEST0002"
VIEWER, ANALYST, MONITOR = ({"Authorization": f"Bearer t_{name}"} for name in ("viewer1", "analyst1", "monitor1"))


@pytest.fixture
def x(db):  # noqa: F811
    return _company(db, "Company X", isin=ISIN_X)


@pytest.fixture
def y(db):  # noqa: F811
    return _company(db, "Company Y", isin=ISIN_Y)


@pytest.fixture
def desk(client, db, monkeypatch):  # noqa: F811
    """Calls below `/lists` as `monitor1` unless another user is named."""
    from arp.api.auth import authorize, current_user
    from arp.api.main import app
    from arp.config import get_settings

    monkeypatch.setenv("ARP_USERS_FILE", str(REPO / "config" / "users.e2e.json"))
    monkeypatch.delitem(app.dependency_overrides, authorize)
    monkeypatch.delitem(app.dependency_overrides, current_user)
    get_settings.cache_clear()

    def call(method: str, path: str, user=MONITOR, **kwargs):
        return client.request(method, f"{DESK}{path}", headers=user, **kwargs)

    yield call
    get_settings.cache_clear()


def _add(desk, company: str, themes=("transition",), version=0, year=Y0, **more) -> dict:
    body = {"company_uuid": company, "themes": list(themes), "why": "Largest emitter", "version": version, **more}
    r = desk("POST", f"/{year}/companies", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _put(desk, company: str, themes, reason="New AI model", version=1, **kwargs):
    more = kwargs.pop("more", {})
    return desk("PUT", f"/{Y0}/companies/{company}", json={"themes": themes, "reason": reason, "version": version, **more}, **kwargs)


def _contact(dsn: str, cid: str, engagement: str, kind: str, day: str, contact: str = "{}") -> None:
    _insert(dsn, "stw_activities", activity_id=cid, engagement_id=engagement, type=kind, occurred_at=f"{day}T00:00:00+00:00",
            extension_metadata=f'{{"contact": {contact}}}')


@needs_pg
def test_a_year_without_a_list_is_an_empty_list(db, desk):  # noqa: F811  # AC-1
    page = desk("GET", "/2040").json()
    assert (page["version"], page["companies"], page["history"]) == (0, [], [])
    assert desk("GET", "/1999").status_code == 422
    assert desk("GET", "").json() == {"years": []}


@needs_pg
def test_adding_and_changing_a_company_is_kept_with_its_reason(db, desk, x):  # noqa: F811  # AC-2, 3, 5, 157
    page = _add(desk, x)
    assert [(c["company_uuid"], c["state"], c["isin"], c["why"]) for c in page["companies"]] == [(x, "none", ISIN_X, "Largest emitter")]
    assert [(h["action"], h["reason"], h["before"], h["after"]) for h in page["history"]] == [("added", "Largest emitter", [], ["transition"])]
    again = desk("POST", f"/{Y0}/companies", json={"company_uuid": x, "themes": ["ai"], "why": "x", "version": 1})
    assert (again.status_code, again.json()["detail"]) == (409, "Already on the list.")

    changed = _put(desk, x, ["ai"], more={"lead": "A. Lead"}).json()
    newest = changed["history"][0]
    assert len(changed["history"]) == 2
    assert (newest["action"], newest["before"], newest["after"], newest["by"]) == ("themes", ["transition"], ["ai"], "monitor1")
    assert newest["also"] == {"lead": [None, "A. Lead"]}
    lead = _put(desk, x, ["ai"], version=2, more={"lead": "B. Lead"}).json()["history"][0]
    assert (lead["action"], lead["before"], lead["after"], lead["also"]) == ("lead", "A. Lead", "B. Lead", {})
    assert desk("GET", "").json() == {"years": [{"year": Y0, "companies": 1, "engaged": 0}]}


@needs_pg
@pytest.mark.parametrize(("change", "status"), [
    ({"reason": "  "}, 422), ({"themes": ["climate_x"]}, 422), ({"themes": []}, 422), ({"themes": ["individual"]}, 422),
    ({"version": 0}, 409), ({"user": VIEWER}, 403)])
def test_a_refused_change_changes_nothing(db, desk, x, change, status):  # noqa: F811  # AC-4, 6, 7, 8
    _add(desk, x)
    r = _put(desk, x, **{"themes": ["transition", "ai"], **change})
    assert r.status_code == status
    if status == 409:
        assert r.json()["detail"] == "Someone else changed this. Reload and try again."
    page = desk("GET", f"/{Y0}").json()
    assert (page["version"], page["companies"][0]["themes"], len(page["history"])) == (1, ["transition"], 1)


@needs_pg
def test_removed_and_put_back_keeps_why(db, desk, x):  # noqa: F811  # AC-12
    _add(desk, x, lead="A. Lead")
    gone = desk("POST", f"/{Y0}/companies/{x}/remove", json={"reason": "Sold", "version": 1}).json()
    assert (gone["companies"], gone["history"][0]["action"], gone["history"][0]["before"]) == ([], "removed", ["transition"])
    back = _add(desk, x, version=2, lead="A. Lead", reason="Undone")
    assert (back["companies"][0]["why"], back["history"][0]["reason"]) == ("Largest emitter", "Undone")
    assert desk("POST", f"/{Y0}/companies/{x}/remove", json={"reason": " ", "version": 3}).status_code == 422


@needs_pg
def test_engaged_only_with_an_answer_in_the_year(db, desk, x):  # noqa: F811  # AC-9, 10, 11, 143, 161
    _add(desk, x)
    _engagement(db, "e1", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="contacted")
    _contact(db, "a0", "e1", "other", f"{Y0}-01-01")

    def seen():
        c = desk("GET", f"/{Y0}").json()["companies"][0]
        return c["state"], c["engaged_on"], c["engaged_kind"], c["contacts"][str(Y0)]

    assert seen() == ("none", None, None, 0)
    _contact(db, "a1", "e1", "letter", f"{Y0}-01-01", '{"answered": false}')
    assert seen() == ("written", None, None, 1)
    _contact(db, "a2", "e1", "call", f"{Y0 - 1}-05-05")
    assert seen() == ("written", None, None, 1)
    _contact(db, "a3", "e1", "call", f"{Y0}-01-02", '{"shared_id": "s"}')
    _contact(db, "a4", "e1", "call", f"{Y0}-01-02", '{"shared_id": "s"}')
    assert seen() == ("engaged", f"{Y0}-01-02", "call", 2)
    company = desk("GET", f"/{Y0}").json()["companies"][0]
    assert (company["contacts"][str(Y0 - 1)], company["stage"], company["result"]) == (1, "Contacted", None)


def _held(dsn: str, company: str, value: float, day: str = "2025-12-31") -> None:
    _sql(dsn, "INSERT INTO portfolios (portfolio_id, name, tags) VALUES ('p1', 'Fund One', '{}') ON CONFLICT DO NOTHING")
    _sql(dsn, "INSERT INTO securities (security_id, name, asset_class, currency, company_uuid) VALUES (:s, 'Share', 'equity', 'EUR', :u)", s=f"s_{company[:8]}", u=company)
    _sql(dsn, """INSERT INTO holdings (portfolio_id, security_id, as_of_date, kind, market_value_eur, company_id)
                 VALUES ('p1', :s, :d, 'portfolio', :v, :u)""", s=f"s_{company[:8]}", d=day, v=value, u=company)


@needs_pg
def test_holdings_are_shown_only_to_who_may_see_them(db, desk, x, y):  # noqa: F811  # AC-15
    _held(db, x, 2_000_000)
    _held(db, y, 5_000_000)
    _add(desk, x)
    mine = desk("GET", f"/{Y0}").json()
    assert (mine["holdings_as_of"], mine["companies"][0]["held_eur"], mine["companies"][0]["portfolios"]) == ("2025-12-31", 2_000_000, 1)
    theirs = desk("GET", f"/{Y0}", ANALYST).json()
    assert theirs["holdings_as_of"] is None
    assert [theirs["companies"][0][k] for k in ("held_eur", "portfolios", "financed_t")] == [None, None, None]
    assert (mine["held_companies"], theirs["held_companies"]) == (2, None)
    held = desk("GET", f"/{Y0}?scope=held").json()["companies"]
    assert [(c["company_uuid"], c["themes"]) for c in held] == [(y, []), (x, ["transition"])]
    assert desk("GET", f"/{Y0}?scope=held", ANALYST).status_code == 403


def _check(desk, text: str, user=MONITOR) -> dict:
    r = desk("POST", f"/{Y0}/check", user, files={"file": ("list.csv", text.encode())})
    assert r.status_code == 200, r.text
    return r.json()


@needs_pg
def test_the_check_of_a_file_stores_nothing(db, desk, x, y):  # noqa: F811  # AC-13, 119, 160
    _held(db, x, 1)
    text = f"ISIN;Theme\n{ISIN_X};Transition, AI, Algorithms\n{ISIN_Y};nature\nXX0000000000;AI\n"
    check = _check(desk, text)
    assert [check[k] for k in ("version", "rows", "on_list", "new", "not_held", "taken_off")] == [0, 3, 0, 1, 1, 0]
    assert sorted((c["change"], c["company_uuid"], c["detail"]) for c in check["changes"]) == [
        ("Not found", None, "XX0000000000"), ("Not held", y, "Nature"), ("Unknown theme", x, "Algorithms")]
    assert check["entries"] == [{"company_uuid": x, "themes": ["transition", "ai"], "individual_theme": None, "lead": None}]
    assert desk("GET", f"/{Y0}").json()["companies"] == []
    without = _check(desk, text, ANALYST)
    assert (without["not_held"], without["new"], [c["change"] for c in without["changes"]]) == (None, 2, ["Not found", "Unknown theme"])
    no_text = _check(desk, f"isin,theme\n{ISIN_X},Individual\n")
    assert ([c["detail"] for c in no_text["changes"]], no_text["entries"]) == (["Individual (no text)"], [])
    assert "Individual" not in no_text["changes"][0]["choices"]
    own = _check(desk, f"isin,theme,individual theme\n{ISIN_X},Individual,Water\n")
    assert (own["changes"], own["entries"][0]["individual_theme"]) == ([], "Water")


def _load(desk, check: dict, **more) -> dict:
    body = {"entries": check["entries"], "removed": [], "file_name": "list.csv", "version": check["version"], **more}
    r = desk("POST", f"/{Y0}/load", json=body)
    assert r.status_code == 200, r.text
    return r.json()


@needs_pg
def test_loading_never_overwrites_a_persons_change_unasked(db, desk, x, y):  # noqa: F811  # AC-14, 158, 159
    _held(db, x, 1)
    _held(db, y, 1)
    loaded = _load(desk, _check(desk, f"isin,theme,lead\n{ISIN_X},Transition,A. Lead\n{ISIN_Y},AI,\n"))
    assert {(h["action"], h["reason"]) for h in loaded["history"]} == {("loaded", "Loaded from list.csv")}
    _put(desk, x, ["nature"])
    check = _check(desk, f"isin,theme\n{ISIN_X},Transition\n")
    assert [(c["change"], c["company_uuid"], c["default"]) for c in check["changes"]] == [
        ("Themes differ", x, "Keep my change"), ("Taken off", y, "Keep")]
    unchanged = _load(desk, check)
    assert (len(unchanged["history"]), len(unchanged["companies"])) == (3, 2)

    check["version"] = unchanged["version"]
    after = _load(desk, check, entries=[check["changes"][0]["entry"]], removed=[y])
    assert [(c["company_uuid"], c["themes"], c["lead"]) for c in after["companies"]] == [(x, ["transition"], "A. Lead")]
    assert [(h["action"], h["reason"]) for h in after["history"][:2]] == [("removed", "Loaded from list.csv"), ("loaded", "Loaded from list.csv")]
    twice = {"entries": [check["changes"][0]["entry"]], "removed": [x], "file_name": "f", "version": after["version"]}
    assert desk("POST", f"/{Y0}/load", json=twice).status_code == 422


@needs_pg
def test_the_file_of_the_list_can_be_loaded_again(db, desk, x, y):  # noqa: F811  # AC-142
    _add(desk, x, ["transition", "supply_chain_human_rights"])
    _add(desk, y, ["ai"], version=1)
    data = desk("GET", f"/{Y0}/file").content
    assert [[c.value for c in row][:4] for row in load_workbook(io.BytesIO(data)).active.iter_rows(min_row=2)] == [
        ["Company X", ISIN_X, None, "Transition; Supply Chain & Human Rights"], ["Company Y", ISIN_Y, None, "AI"]]
    assert [r.isin for r in read_file(data, "a.xlsx")] == [ISIN_X, ISIN_Y]
    filtered = desk("GET", f"/{Y0}/file?theme=ai&theme=nature").content
    assert [r.isin for r in read_file(filtered, "a.xlsx")] == [ISIN_Y]
    assert desk("GET", f"/{Y0}/file?scope=held", ANALYST).status_code == 403
    header = [c.value for c in next(load_workbook(io.BytesIO(desk("GET", f"/{Y0}/file", ANALYST).content)).active.iter_rows())]
    assert "Held EUR" not in header


@needs_pg
def test_the_company_page_shows_the_themes_of_the_list(db, desk, client, x):  # noqa: F811  # AC-22, 118
    address = f"/api/stewardship/issuers/{x}/stewardship"
    assert client.get(address).json()["programmes"] == []
    _add(desk, x, ["ai", "transition"])
    _engagement(db, "e1", f"isin_{ISIN_X}", x, theme="Net zero", fir_theme="climate_mitigation", status="open")
    assert client.get(address).json()["programmes"] == [
        {"programme_id": "ai", "label": "AI", "covered": False}, {"programme_id": "transition", "label": "Transition", "covered": True}]


@needs_pg
def test_a_reason_for_a_company_not_engaged(db, desk, x):  # noqa: F811
    _add(desk, x, year=Y0 - 1)
    page = desk("PUT", f"/{Y0 - 1}/companies/{x}/not-engaged", json={"reason": "Merged", "version": 1}).json()
    assert (page["companies"][0]["not_engaged_reason"], page["history"][0]["action"]) == ("Merged", "not_engaged")


# --- rules without a database ---


def test_theme_of_an_engagement():
    assert theme_of("ai", "Transition", None) == "ai"
    assert theme_of(None, "TRANSITION", "human_rights") == "transition"
    assert theme_of(None, "x", "human_rights") == "supply_chain_human_rights"
    assert theme_of(None, "board_governance", None) == "corporate_governance"
    assert theme_of(None, "position_review", None) == "individual"


def _record(**dates) -> CompanyRecord:
    goal = {"started_on": "2024-03-01", "closed_on": None, "result": None, **dates}
    engagement = Engagement("e", "ai", "resolved" if goal["closed_on"] else "open", "Promised", "change", "2024-03-01", goal["closed_on"], False)
    return CompanyRecord([engagement], [], [Objective("e", **goal)])


def test_a_later_closing_does_not_change_an_earlier_year():  # AC-156
    reached = _record(closed_on="2026-02-01", result="achieved")
    assert [result_in(reached, year) for year in (2023, 2024, 2025, 2026, 2027)] == [None, "still_open", "still_open", "reached", None]
    assert result_in(_record(closed_on="2025-02-01", result="partially_achieved"), 2025) == "partly"
    assert result_in(_record(closed_on="2025-02-01", result="abandoned"), 2025) == "not_reached"


def test_the_first_result_that_applies_is_shown():
    talk = Engagement("t", "ai", "open", "Goal set", "information", "2024-01-01", None, False)
    bare = Engagement("n", "ai", "open", "Contacted", "change", "2024-01-01", None, False)
    unknown_day = Engagement("u", "ai", "closed", "Contacted", "change", "2024-01-01", None, False)
    assert result_in(CompanyRecord([bare], [], []), 2024) == "no_goal"
    assert result_in(CompanyRecord([bare, talk], [], []), 2024) == "information"
    assert result_in(CompanyRecord([unknown_day], [], []), 2024) is None
    assert stage_of([talk, bare, unknown_day]) == "Contacted"
    assert stage_of([talk]) is None


def test_the_first_answered_contact_counts():
    def contact(day, answered, shared=None):
        return Contact("e", day, "email", answered, shared, False)

    contacts = [contact("2025-01-01", False), contact("2025-02-01", True, "s"), contact("2025-02-01", True, "s"), contact("2025-03-01", True)]
    assert state_in(contacts, 2025) == ("engaged", "2025-02-01", "email")
    assert (contacts_in(contacts, 2025), contacts_in(contacts, 2024)) == (3, 0)


def test_a_file_row_without_a_theme_keeps_the_list_and_two_rows_are_one():
    lst = EngagementList()
    add(lst, Entry(company_uuid="x", themes=["ai"]), Change(by="a", reason="r"))
    matched = {2: ("x", "X"), 3: ("y", "Y"), 4: ("y", "Y"), 5: ("z", "Z")}
    rows = [FileRow(2, lead="L"), FileRow(3, themes="AI"), FileRow(4, themes="Nature"), FileRow(5)]
    check = compare(rows, matched, lst, None, Names({}))
    assert [(e.company_uuid, e.themes, e.lead) for e in check.entries] == [("x", ["ai"], "L"), ("y", ["ai", "nature"], None)]
    assert [(c.change, c.detail) for c in check.changes] == [("Unknown theme", "No theme")]


@pytest.mark.parametrize("data", [b"", b"Company,Theme\nX,AI", b"ISIN\nDE1"])
def test_a_file_without_the_needed_columns_is_refused(data):
    with pytest.raises(DeskError, match="needs a column"):
        read_file(data, "f.csv")
    with pytest.raises(DeskError, match="could not be read"):
        read_file(b"no zip", "f.xlsx")


def test_a_csv_in_the_code_page_of_windows_keeps_its_umlauts():
    lines = "ISIN;Theme;Lead\nDE1;AI;J. Müller"
    assert [r.lead for encoding in ("cp1252", "utf-8", "utf-8-sig") for r in read_file(lines.encode(encoding), "f.csv")] == ["J. Müller"] * 3


@needs_pg
def test_merging_two_listed_companies_leaves_one_entry(db, desk, x, y):  # noqa: F811
    z = _company(db, "Company Z", isin="DE000TEST0003")
    _add(desk, x, ["ai"], lead="X. Lead")
    _add(desk, y, ["transition", "ai"], version=1)
    _add(desk, y, ["nature"], year=Y0 + 1)
    with transaction(db) as session:
        merge(session, UUID(x), UUID(y))
    page = desk("GET", f"/{Y0}").json()
    assert [(c["company_uuid"], c["themes"], c["lead"]) for c in page["companies"]] == [(x, ["ai", "transition"], "X. Lead")]
    assert {h["company_uuid"] for h in page["history"]} == {x}
    assert [(c["company_uuid"], c["isin"]) for c in desk("GET", f"/{Y0 + 1}").json()["companies"]] == [(x, ISIN_X)]
    with transaction(db) as session:
        merge(session, UUID(z), UUID(x))
    assert [c["company_uuid"] for c in desk("GET", f"/{Y0}").json()["companies"]] == [z]
