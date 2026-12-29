"""The fact file, the repeat cases and the saved layouts of Voting Analytics (spec voting-dashboards, slice G)."""

from __future__ import annotations

import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import Text, func, select, update

from arp.api.routers.stewardship_voting_stats import Cube
from arp.db.engine import get_engine
from arp.db.models import Company
from arp.db.postgres_models import StwCompanyModel, VoteDecisionModel, VoteFundModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_cube, vote_dashboards, vote_index
from tests.test_vote_lines_pg import PAY, filed, own  # noqa: F401  (fixtures)
from tests.test_vote_stats_pg import BASE, client  # noqa: F401  (fixture)

DASHBOARD = f"{BASE}/dashboards/d1"


def _cube(client, **headers):  # noqa: F811
    res = client.get(f"{BASE}/cube", headers=headers)
    assert res.status_code == 200, res.text
    Cube.model_validate(res.json())
    return res.json()


def _folded(cube, *, source=None):
    """Number of items per kind and meeting: (meeting, kind, count)."""
    for meeting in cube["meetings"]:
        if source in (None, meeting[0]):
            numbers = meeting[7]
            for at, count in zip(numbers[::2], numbers[1::2], strict=True):
                yield meeting, cube["kinds"][at], count


def test_cube_holds_every_own_vote_once(client, own):  # AC-58  # noqa: F811
    cube = _cube(client)
    facts = list(_folded(cube, source="vds"))
    assert len(cube["meetings"]) == 3 and sum(n for _, _, n in facts) == 6
    assert sum(n for _, kind, n in facts if kind["against"]) == 3 and sum(n for _, kind, n in facts if kind["reason"]) == 2
    pay = next(kind for _, kind, _ in facts if kind["area"] == "pay" and kind["against"])
    assert pay == {
        "category": ["SECTION 14A SAY-ON-PAY VOTES"], "vote": "against", "proponent": "issuer", "pillar": "G", "topic": None,
        "area": "pay", "guidelines": ["pay.performance_alignment"], "against": True, "reason": True,
    }  # fmt: skip


def test_cube_names_company_and_funds_of_a_meeting(client, own):  # noqa: F811
    cube = _cube(client)
    meeting = next(m for m in cube["meetings"] if m[1] == "2025-05-01")
    company = cube["companies"][meeting[2]]
    assert (company["name"], company["isin"], meeting[3], meeting[4]) == ("Alpha AG", "DE0000000011", "DE", "Europe (ex-UK)")
    held = client.get(f"{BASE}/stats", params={"group_by": "year", "year": 2025, "company": "Alpha AG", "fund": [cube["funds"][f]["fund_id"] for f in meeting[6]]})
    assert meeting[6] and held.json()["totals"]["meetings"] == 1


def test_a_company_keeps_its_isin_and_every_name(client, own):  # noqa: F811
    with transaction(own) as s:
        s.add(VoteMeetingModel(meeting_id="new", source="vds", external_id="new", issuer_name="Alpha SE", isin="DE0000000011", meeting_date=datetime(2026, 5, 1, tzinfo=UTC)))
        s.flush()
        s.add(VoteItemModel(item_id="new:1", source="vds", external_id="new:1", meeting_id="new", description="Approve the accounts", categories=[]))
    companies = [c for c in _cube(client)["companies"] if c["isin"] == "DE0000000011"]
    assert [(c["name"], c["names"]) for c in companies] == [("Alpha SE", ["Alpha SE", "Alpha AG"])]


def test_a_meeting_without_an_isin_belongs_to_the_company_of_its_name(client, own):  # noqa: F811
    with transaction(own) as s:
        s.add(VoteMeetingModel(meeting_id="new", source="vds", external_id="new", issuer_name="Alpha AG", isin=None, meeting_date=datetime(2023, 5, 2, tzinfo=UTC)))
        s.flush()
        s.add(VoteItemModel(item_id="new:1", source="vds", external_id="new:1", meeting_id="new", description="Elect John Doe as director", categories=[]))
        s.flush()
        s.add(VoteDecisionModel(decision_id="new:1", source="vds", external_id="new:1", item_id="new:1", vote="against", against_management=True))
    cube = _cube(client)
    (alpha,) = [n for n, c in enumerate(cube["companies"]) if c["name"] == "Alpha AG"]
    assert cube["companies"][alpha]["isin"] == "DE0000000011" and [m[1] for m in cube["meetings"] if m[2] == alpha][-1] == "2023-05-02"
    assert [i["isin"] for i in client.get(f"{BASE}/repeats").json()["items"]] == ["DE0000000011"]  # John Doe, 2023 and 2024
    found = client.get(BASE, params={"company": "DE0000000011"}).json()
    assert found["total"] == client.get(BASE, params={"company": "Alpha AG"}).json()["total"] and found["items"][-1]["meeting_date"] == "2023-05-02"


def test_a_company_without_votes_does_not_move_the_stamp(client, own):  # noqa: F811
    first = client.get(f"{BASE}/cube").json()["stamp"]
    with transaction(own) as s:
        s.add(Company(name="Not voted on"))
    assert client.get(f"{BASE}/cube").json()["stamp"] == first


def test_cube_is_sent_again_only_after_a_change(client, own):  # AC-59  # noqa: F811
    first = client.get(f"{BASE}/cube")
    same = client.get(f"{BASE}/cube", headers={"If-None-Match": first.headers["etag"]})
    assert (same.status_code, same.content) == (304, b"")
    with transaction(own) as s:
        s.execute(update(VoteDecisionModel).where(VoteDecisionModel.rationale == PAY).values(rationale=PAY + " Again."))
    changed = client.get(f"{BASE}/cube", headers={"If-None-Match": first.headers["etag"]})
    assert changed.status_code == 200 and changed.headers["etag"] != first.headers["etag"]


def test_the_dates_an_analyst_sets_do_not_make_the_file_again(client, own, monkeypatch):  # noqa: F811
    first = client.get(f"{BASE}/cube")
    monkeypatch.setattr(vote_cube, "_build", lambda *_: pytest.fail("made again"))
    with transaction(own) as s:
        s.execute(update(VoteMeetingModel).values(record_date=date(2025, 4, 1), cutoff_at=datetime(2025, 4, 20, tzinfo=UTC), market_tz="Europe/Berlin"))
    assert client.get(f"{BASE}/cube").headers["etag"] == first.headers["etag"]


def _made_now(dsn, monkeypatch):
    """The file and the repeats made of the votes as they are now, without the stamp."""
    monkeypatch.setattr(vote_index, "_labels", vote_index.Kept())
    with transaction(dsn) as s:
        data = vote_cube._build(s, "")
    return data.cube, data.repeats


@pytest.mark.parametrize("table", [t for t in vote_index._READ if t.__tablename__ != "vote_meeting_funds"], ids=lambda t: t.__tablename__)
def test_a_column_the_stamp_leaves_out_does_not_move_the_file(own, filed, monkeypatch, table):  # noqa: F811
    """Fails when the file starts to read a column that is not in `_READ`: its changes would go unseen."""
    with transaction(own) as s:
        company = Company(name="Alpha AG", sector="Energy")
        s.add_all([company, StwCompanyModel(company_id="stw", source="vds", external_id="stw", name="Alpha", sector="Energy")])
        s.flush()
        s.execute(update(VoteMeetingModel).values(company_uuid=company.id, company_id="stw"))
    before = _made_now(own, monkeypatch)
    key = next(iter(table.__table__.primary_key))
    others = [c for c in table.__table__.columns if c.name not in {r.key for r in vote_index._READ[table]} and not c.foreign_keys]
    values = {str: func.concat("changed ", key.cast(Text)), date: date(2001, 1, 1), datetime: datetime(2001, 1, 1, tzinfo=UTC), float: 7.0, int: 7, bool: True}
    with transaction(own) as s:
        stamp = vote_index.stamp(s)
        s.execute(update(table).values({c.name: "01-31" if c.name == "fiscal_year_end" else values[c.type.python_type] for c in others if c.type.python_type in values}))
    with transaction(own) as s:
        assert vote_index.stamp(s) == stamp
    assert others and _made_now(own, monkeypatch) == before


@pytest.mark.parametrize(("table", "column", "value"), [
    (VoteMeetingModel, "meeting_date", None), (VoteMeetingModel, "country", "JP"), (VoteItemModel, "description", None), (VoteItemModel, "categories", []),
    (VoteDecisionModel, "against_management", None), (VoteDecisionModel, "rationale", "Other"), (VoteFundModel, "name", "Other"),
])  # fmt: skip
def test_a_value_the_file_shows_moves_the_stamp(own, table, column, value):  # noqa: F811
    with transaction(own) as s:
        before = vote_index.stamp(s)
        s.execute(update(table).values({column: value}))
    with transaction(own) as s:
        assert vote_index.stamp(s) != before


def test_two_votes_that_swap_their_values_move_the_stamp(own):  # noqa: F811
    """A corrected upload where two votes were mixed up: the same values, on other items."""
    stamps = set()
    with transaction(own) as s:
        keys = sorted(s.scalars(select(VoteDecisionModel.decision_id)))
        s.execute(update(VoteDecisionModel).values(vote="for", against_management=False))
    for key in keys:  # the one vote against sits on another item each time
        with transaction(own) as s:
            s.execute(update(VoteDecisionModel).values(against_management=VoteDecisionModel.decision_id == key))
        with transaction(own) as s:
            stamps.add(vote_index.stamp(s))
    assert len(keys) > 4 and len(stamps) == len(keys)


def test_a_file_that_a_write_overtook_is_not_kept(client, own, monkeypatch):  # noqa: F811
    """The country changes while the file is made and changes back: the next reader must not get the other country."""
    def country(value):
        with transaction(own) as s:
            s.execute(update(VoteMeetingModel).values(country=value))

    def countries():
        return {m[3] for m in _cube(client)["meetings"]}

    country("FR")
    build = vote_cube._build

    def overtaken(session, stamp):
        country("JP")
        return build(session, stamp)

    monkeypatch.setattr(vote_cube, "_build", overtaken)
    assert countries() == {"JP"}
    monkeypatch.setattr(vote_cube, "_build", build)
    country("FR")
    assert countries() == {"FR"}
    _restart(monkeypatch)
    assert countries() == {"FR"}


def test_cube_counts_like_the_statistics(client, own, filed):  # AC-102  # noqa: F811
    items, against = Counter(), Counter()
    for meeting, kind, count in _folded(_cube(client)):
        for category in kind["category"]:
            if meeting[1]:
                items[category, meeting[1][:4]] += count
                against[category, meeting[1][:4]] += count * kind["against"]
    rows = client.get(f"{BASE}/stats", params={"group_by": "category", "then_by": "year", "source": "all", "limit": 50, "then_limit": 50}).json()["rows"]
    assert rows and {(r["key"], r["key2"]): (r["items"], r["against_management"]) for r in rows} == {k: (n, against[k]) for k, n in items.items()}


def _john_doe(dsn, when, *, against):
    """One more meeting of Alpha AG where John Doe stands for election."""
    key = f"alpha-{when}"
    with transaction(dsn) as s:
        s.add(VoteMeetingModel(meeting_id=key, source="vds", external_id=key, issuer_name="Alpha AG", isin="DE0000000011", meeting_date=datetime.fromisoformat(f"{when}T00:00+00:00")))
        s.flush()
        s.add(VoteItemModel(item_id=key, source="vds", external_id=key, meeting_id=key, description="Elect John Doe as director", categories=["DIRECTOR ELECTIONS"], proponent="issuer"))
        s.flush()
        s.add(VoteDecisionModel(decision_id=key, source="vds", external_id=key, item_id=key, vote="against" if against else "for", against_management=against))


def test_an_item_voted_against_twice_is_a_repeat(client, own):  # AC-60  # noqa: F811
    assert client.get(f"{BASE}/repeats").json()["items"] == []
    _john_doe(own, "2023-05-02", against=True)
    body = client.get(f"{BASE}/repeats").json()
    assert (body["again"], body["back"]) == (1, 0)
    assert body["items"] == [{
        "company": "Alpha AG", "isin": "DE0000000011", "item": "Election: John Doe", "category": ["DIRECTOR ELECTIONS"], "pillar": "G", "area": "board",
        "meetings": [{"date": "2023-05-02", "against": True}, {"date": "2024-05-02", "against": True}],
    }]  # fmt: skip


def test_an_item_voted_for_the_next_time_is_no_repeat(client, own):  # AC-125  # noqa: F811
    _john_doe(own, "2025-05-02", against=False)
    assert client.get(f"{BASE}/repeats").json() == {"again": 0, "back": 1, "items": []}


def _restart(monkeypatch):
    """A new server process: nothing in memory."""
    monkeypatch.setattr(vote_cube, "_kept", vote_index.Kept())


def test_a_restarted_server_reads_the_stored_file(client, own, monkeypatch):  # noqa: F811
    _john_doe(own, "2023-05-02", against=True)
    before = client.get(f"{BASE}/cube"), client.get(f"{BASE}/repeats").json()
    _restart(monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(vote_cube, "_build", lambda *_: pytest.fail("made again"))
        after = client.get(f"{BASE}/cube"), client.get(f"{BASE}/repeats").json()
    assert (after[0].content, after[0].headers["etag"], after[1]) == (before[0].content, before[0].headers["etag"], before[1])


@pytest.mark.parametrize("changed", ["votes", "code"])
def test_a_stored_file_of_other_votes_or_older_code_is_made_again(client, own, monkeypatch, changed):  # noqa: F811
    client.get(f"{BASE}/cube")
    _restart(monkeypatch)
    if changed == "votes":
        _john_doe(own, "2023-05-02", against=True)
    else:
        monkeypatch.setattr(vote_cube, "_CODE", "older")
    made = []
    build = vote_cube._build
    monkeypatch.setattr(vote_cube, "_build", lambda *a: made.append(1) or build(*a))
    assert len(_cube(client)["meetings"]) == (4 if changed == "votes" else 3) and made == [1]


def test_requests_that_wait_for_the_file_hold_no_connection(own, monkeypatch):  # noqa: F811
    """Else a crowd right after a load would use up the pool, and the one that makes the file could not store it."""
    _restart(monkeypatch)
    in_use = []
    build = vote_cube._build

    def slow(*args):
        time.sleep(0.5)  # the others have their stamp by now and wait
        in_use.append(get_engine(own).pool.checkedout())  # before the first query of `build`
        return build(*args)

    monkeypatch.setattr(vote_cube, "_build", slow)
    with ThreadPoolExecutor(5) as pool:
        found = list(pool.map(vote_cube.screen_data, [own] * 5))
    assert in_use == [0] and len({f.etag for f in found}) == 1


def test_a_layout_keeps_page_kind_and_size(client):  # AC-72, AC-76, AC-100  # noqa: F811
    body = {"title": "T", "page": "company", "widgets": [{"title": "W", "kind": "timeline", "size": 6}]}
    assert client.put(DASHBOARD, json=body).status_code == 200
    found = client.get(DASHBOARD).json()
    widget = found["widgets"][0]
    assert (found["page"], widget["kind"], widget["size"], widget["group_by"], widget["filters"]["source"]) == ("company", "timeline", 6, None, [])
    assert client.get(f"{BASE}/dashboards").json() == [{"id": "d1", "title": "T", "page": "company", "widgets": 1}]


@pytest.mark.parametrize(
    ("page", "patch"),
    [("overview", {"kind": "bogus"}), ("overview", {"size": 5}), ("overview", {"more": ["items"] * 4}), ("bogus", {}), ("overview", {"group_by": None})],
)
def test_a_wrong_layout_is_refused(client, page, patch):  # AC-73, AC-75  # noqa: F811
    widget = {"title": "W", "group_by": "year", **patch}
    assert client.put(DASHBOARD, json={"title": "T", "page": page, "widgets": [widget]}).status_code == 422


def test_a_dashboard_from_before_the_pages_keeps_every_source(client, own):  # AC-74  # noqa: F811
    widget = {"title": "W", "group_by": "year", "then_by": None, "measure": "items", "chart": "bar", "filters": {"source": [], "year": [2025]}}
    vote_dashboards.repo(own).put("d1", {"title": "Old", "widgets": [widget]})
    found = client.get(DASHBOARD).json()
    read = found["widgets"][0]
    assert (found["page"], read["kind"], read["size"], read["chart"]) == ("overview", "chart", 3, "bar")
    assert (read["filters"]["source"], read["filters"]["year"]) == (["all"], [2025])


def test_a_layout_counts_by_what_only_the_fact_file_knows(client, own):  # AC-101  # noqa: F811
    widget = {"title": "W", "kind": "chart", "group_by": "area", "measure": "with_reason", "chart": "bar", "filters": {"topic": ["Virtual meetings"]}}
    assert client.put(DASHBOARD, json={"title": "T", "page": "overview", "widgets": [widget]}).status_code == 200
    read = client.get(DASHBOARD).json()["widgets"][0]
    assert {k: read[k] for k in ("group_by", "measure", "chart")} == {"group_by": "area", "measure": "with_reason", "chart": "bar"}
    assert read["filters"]["topic"] == ["Virtual meetings"]
    assert client.get(f"{BASE}/stats", params={"group_by": "area"}).status_code == 422
