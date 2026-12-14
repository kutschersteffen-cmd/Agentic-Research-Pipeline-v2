"""stewardiq-stewardos slice 5: voting overrides per client mandate and the split matrix, summary and CSV. Uses the
F-meeting, F-facts and F-filed of test_stewardship_voting_api; F-mandate is two tagged portfolios."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import csv
import io

import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.domains.stewardiq.vote_split import mandate_direction
from arp.schemas.portfolio import Portfolio
from arp.storage.portfolio_store_factory import build_portfolio_store
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    DSN,
    _as,
    db,
    evaluated,
    head_db,
)

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")

MANDATES = "/api/stewardship/mandates"
CLIMATE = {"exception_type": "voting_override", "theme": "climate.shareholder_proposals", "vote_direction": "against",
           "note": "Client votes climate proposals stricter"}  # fmt: skip
SOCIAL = CLIMATE | {"theme": "social.shareholder_proposals", "vote_direction": "abstain"}


@pytest.fixture
def mandates(db):  # F-mandate
    store = build_portfolio_store(get_settings())
    for pid, client, name in (("p_pfn", "pfn", "Pension fund North"), ("p_ins", "ins", "Insurance Group")):
        store.save_portfolio(Portfolio(portfolio_id=pid, name=pid, tags=[f"client:{client}", f"client_name:{name}"]))
    with db.begin() as conn:
        conn.execute(text("DELETE FROM stw_client_exceptions"))
    yield
    with db.begin() as conn:
        conn.execute(text("DELETE FROM stw_client_exceptions"))
        conn.execute(text("DELETE FROM portfolios WHERE portfolio_id IN ('p_pfn', 'p_ins')"))


def add(mandate, body, user="analyst1"):
    return _as(user).post(f"{MANDATES}/{mandate}/exceptions", json=body)


def adopt(mandate, body, creator="analyst1", approver="approver1"):
    r = add(mandate, body, creator)
    assert r.status_code == 201, r.text
    d = _as(approver).post(f"{MANDATES}/{mandate}/exceptions/{r.json()['exception_id']}/decision", json={"decision": "adopt"})
    assert d.status_code == 200, d.text
    return d.json()


def get(path):
    return _as("viewer1").get(f"{BASE}/{path}")


def test_voting_override_is_created_pending(mandates):  # AC-67
    r = add("pfn", CLIMATE)
    assert r.status_code == 201, r.text
    assert (r.json()["vote_direction"], r.json()["decision"], r.json()["company_id"]) == ("against", "pending", None)


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"vote_direction": None}, "vote_direction is required for voting_override"),  # AC-68a
        ({"company_id": "c_x"}, "company_id is not allowed for voting_override"),  # AC-68b
        ({"theme": "climate.nothing"}, "Unknown voting position 'climate.nothing'"),  # AC-68c
        ({"vote_direction": "withhold"}, "vote_direction must be for, against or abstain"),  # AC-69d
        ({"theme": None}, "Unknown voting position 'None'"),
    ],
)
def test_voting_override_refusals(mandates, body, detail):
    r = add("pfn", CLIMATE | body)
    assert (r.status_code, r.json()["detail"]) == (422, detail)


def test_other_types_refuse_a_vote_direction(mandates):  # AC-68d
    r = add("pfn", {"exception_type": "exclusion_list", "company_id": "c_a", "note": "x", "vote_direction": "for"})
    assert (r.status_code, r.json()["detail"]) == (422, "vote_direction is only allowed for voting_override")
    r = add("pfn", {"exception_type": "exclusion_list", "note": "x"})
    assert (r.status_code, r.json()["detail"]) == (422, "company_id is required")


def test_pending_override_changes_nothing(mandates, evaluated):  # AC-69b
    assert add("pfn", CLIMATE).status_code == 201
    matrix = get("meetings/M1/split").json()
    assert all(set(i["directions"].values()) == {i["house"]} for i in matrix["items"])


def test_split_matrix_and_house_untouched(mandates, evaluated):  # AC-179, AC-180
    adopt("pfn", CLIMATE)
    matrix = get("meetings/M1/split").json()
    assert matrix["mandates"] == [
        {"mandate_id": "ins", "label": "Insurance Group"},
        {"mandate_id": "pfn", "label": "Pension fund North"},
    ]
    by_number = {i["item_number"]: i for i in matrix["items"]}
    assert list(by_number) == ["1", "2", "3", "4", "5", "6", "7"]
    assert (by_number["5"]["house"], by_number["5"]["directions"]) == ("refer", {"ins": "refer", "pfn": "against"})
    assert all(set(i["directions"].values()) == {i["house"]} for n, i in by_number.items() if n != "5")
    assert get("meetings/M1").json()["items"][4]["recommendation"]["final_direction"] == "refer"
    assert get("meetings/NOPE/split").status_code == 404


def test_split_summary_and_csv(mandates, evaluated):  # AC-70, AC-181
    adopt("pfn", CLIMATE)
    adopt("ins", SOCIAL, approver="approver2")
    summary = get("split-summary").json()
    assert summary == {"split_items": 2, "mandates": [
        {"mandate_id": "ins", "label": "Insurance Group", "voting_overrides": 1, "split_items": 1},
        {"mandate_id": "pfn", "label": "Pension fund North", "voting_overrides": 1, "split_items": 1}]}  # fmt: skip
    r = get("export-split.csv?meeting_id=M1")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows == [
        ["company", "meeting_date", "item_number", "mandate", "house_direction", "mandate_direction"],
        ["Test Corp", "2025-05-14", "5", "Pension fund North", "refer", "against"],
        ["Test Corp", "2025-05-14", "7", "Insurance Group", "refer", "abstain"],
    ]
    assert get("export-split.csv?meeting_id=NOPE").status_code == 404


def test_declined_override_does_not_count(mandates, evaluated):
    r = add("pfn", CLIMATE).json()
    d = _as("approver1").post(f"{MANDATES}/pfn/exceptions/{r['exception_id']}/decision", json={"decision": "decline"})
    assert d.status_code == 200
    assert get("split-summary").json()["split_items"] == 0


TRACE = [{"issue_id": "board.attendance", "outcome": "skipped"}, {"issue_id": "pay.quantum", "outcome": "not_checked"}]


def test_mandate_direction_uses_the_oldest_checked_override():  # AC-72
    assert mandate_direction(TRACE, "for", [("board.attendance", "against")]) == "for"  # skipped in the trace
    assert (
        mandate_direction(TRACE, "for", [("board.attendance", "against"), ("pay.quantum", "abstain"), ("pay.quantum", "against")])
        == "abstain"
    )
    assert mandate_direction(TRACE, "for", []) == "for"
