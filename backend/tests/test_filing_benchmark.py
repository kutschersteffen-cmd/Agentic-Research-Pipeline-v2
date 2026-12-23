"""The index fund's filing (`npx_urth_demo`) is only a benchmark: research, meeting lists and season backtests use our own
meetings (`vds`), and the fund's vote is the one on the same item at the filed meeting of the same ISIN and day."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.domains.stewardiq import vote_store
from tests.test_stewardship_voting_api import BASE, CU1, DSN, _as, backtest, evaluate, head_db, seed_facts  # noqa: F401
from tests.test_stewardship_voting_api import db as voting_db  # noqa: F401
from tests.test_vote_policies import compare

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
ISIN = "US0000000001"


@pytest.fixture
def db(voting_db):
    with voting_db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace IN ('vote_comparisons', 'vote_backtests')"))
    return voting_db


@pytest.fixture
def both(db):
    """M1 with its votes is our own meeting; F1 is the fund's filing of the same meeting, with another vote on Anna Berg."""
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET source = 'vds', isin = :i WHERE meeting_id = 'M1'"), {"i": ISIN})
        conn.execute(text("UPDATE vote_decisions SET vote = 'for' WHERE item_id = 'M1-1'"))
    filed(db, "F1", ("DIRECTOR: Anna Berg", "against"), ("An item we do not have", "for"))
    return db


def filed(db, meeting: str, *votes: tuple[str, str]) -> None:
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, company_uuid, meeting_date) VALUES (:m, 'npx_urth_demo', :i, :c, '2025-05-14T00:00:00+00')"),
                     {"m": meeting, "i": ISIN, "c": CU1})  # fmt: skip
        for n, (description, vote) in enumerate(votes, start=1):
            key = {"i": f"{meeting}-{n}", "m": meeting, "d": description, "v": vote}
            conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES (:i, 'npx_urth_demo', :m, :d)"), key)
            conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES (:i, 'npx_urth_demo', :i, :v)"), key)


def listed() -> list[str]:
    return [m["meeting_id"] for m in _as("viewer1").get(f"{BASE}/meetings", params={"status": "all"}).json()]


def fund_votes() -> dict[str, str | None]:
    return {i["item_id"]: i["vote"] for i in compare(versions=[0], against="fund")["items"]}


def test_the_filed_meeting_is_listed_only_without_own_votes(both):  # AC-45
    assert listed() == ["M1"]
    with both.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET source = 't' WHERE meeting_id = 'M1'"))
    assert sorted(listed()) == ["F1", "M1"]


def test_a_policy_is_compared_with_the_fund_and_with_our_own_vote(both):  # AC-46
    seed_facts()
    evaluate()
    fund = fund_votes()
    assert fund["M1-1"] == "against" and {v for i, v in fund.items() if i != "M1-1"} == {None}  # the fund has no other item of ours
    assert next(i["vote"] for i in compare(versions=[0], against="own")["items"] if i["item_id"] == "M1-1") == "for"


def test_our_own_vote_is_the_one_on_the_item_itself(both):
    """A second meeting of ours on the same day (289 such days in the pack) does not make our vote unclear."""
    seed_facts()
    evaluate()
    with both.begin() as conn:
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('OWN2', 'vds', :i, '2025-05-14T00:00:00+00')"), {"i": ISIN})
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES ('OWN2-1', 'vds', 'OWN2', 'Elect Director Anna Berg')"))
        conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES ('OWN2-1', 'vds', 'OWN2-1', 'against')"))
    assert next(i["vote"] for i in compare(versions=[0], against="own")["items"] if i["item_id"] == "M1-1") == "for"


def test_an_unclear_match_with_the_fund_is_not_compared(both):
    seed_facts()
    evaluate()
    with both.begin() as conn:
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES ('F1-9', 'npx_urth_demo', 'F1', 'Elect Director Anna Berg')"))
    assert fund_votes()["M1-1"] is None  # two filed items with her name
    with both.begin() as conn:
        conn.execute(text("DELETE FROM vote_items WHERE item_id = 'F1-9'"))
    assert fund_votes()["M1-1"] == "against"
    filed(both, "F2", ("Elect Director Anna Berg", "against"))
    assert fund_votes()["M1-1"] is None  # two filed meetings on that day


def test_a_season_backtest_counts_our_own_items_and_compares_with_the_fund(both):  # AC-47
    seed_facts()
    total = backtest({"version": 0, "seasons": [2025], "vote_source": "npx"})["total"]
    with both.connect() as conn:
        ours = conn.scalar(text("SELECT count(*) FROM vote_items WHERE meeting_id = 'M1'"))
    assert total["items"] == ours
    assert total["vs_votes"]["checked"] == 1  # the one item that the fund filed under the same name


def test_items_stand_in_the_order_of_their_numbers():
    """Our own meetings number their items 1.1, 1.2, 2; the filing only 1, 2, 3."""
    numbers = ["2", "10", None, "1.10", "1.2", "3", "1b", "1.1"]
    assert sorted(numbers, key=lambda n: vote_store._item_sort({"item_number": n})) == ["1.1", "1.2", "1.10", "1b", "2", "3", "10", None]
