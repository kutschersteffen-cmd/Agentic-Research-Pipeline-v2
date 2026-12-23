"""Vote lines with labels, the new filters, own votes by default and the readable export (spec voting-dashboards, slice F).
Fixture H is fixture F with two published reasons, optionally next to one filed meeting of the index fund."""

from __future__ import annotations

import csv
import io
import json

import pytest
from openpyxl import load_workbook
from sqlalchemy import update

from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_index, vote_labels
from arp.domains.stewardiq.vds_load import classify, load_vds
from arp.domains.stewardiq.vote_labels import FILING_SOURCE
from arp.domains.stewardiq.vote_stats import VoteFilter, count_items
from tests.test_vds_load_pg import _fixture
from tests.test_vote_stats_pg import BASE, client  # noqa: F401  (fixture)

PAY = (
    "Against - 2.1.2. A vote AGAINST is warranted because no system is in place that entitles the company to recover any sums "
    "already paid (e.g. claw-back-system)."
)
CLIMATE = "For - We consider shareholder proposals on a case-by-case basis."
CLAWBACK = "Pay that was already paid can be recovered (clawback)."


@pytest.fixture
def own(pg, tmp_path):
    _fixture(tmp_path)
    ballots = tmp_path / "ballots_2025.jsonl"
    text = ballots.read_text(encoding="utf-8").replace('"3.2.8 clawback missing"', json.dumps(PAY)).replace('"rationale": "climate"', f'"rationale": {json.dumps(CLIMATE)}')
    ballots.write_text(text, encoding="utf-8")
    with transaction(pg) as s:
        load_vds(s, tmp_path, years=[2024, 2025], customer_id=1)
    return pg


def _add_meeting(dsn, source, numbers, *, key="m", **meeting):
    """A meeting with one item per number, all voted against."""
    with transaction(dsn) as s:
        s.add(VoteMeetingModel(meeting_id=key, source=source, external_id=key, issuer_name="Gamma Corp", isin="US0000000031", **meeting))
        s.flush()
        for n, number in enumerate(numbers):
            item = f"{key}:{n + 1}"
            s.add(VoteItemModel(item_id=item, source=source, external_id=item, meeting_id=key, item_number=number, description="Elect a director", categories=["DIRECTOR ELECTIONS"], proponent="issuer"))
            s.flush()
            s.add(VoteDecisionModel(decision_id=item, source=source, external_id=item, item_id=item, vote="against", against_management=True))


@pytest.fixture
def filed(pg):
    _add_meeting(pg, FILING_SOURCE, ["1"], key="filed")


def _votes(client, **params):  # noqa: F811
    res = client.get(BASE, params=params)
    assert res.status_code == 200, res.text
    return res.json()


def _sources(client, **params):  # noqa: F811
    res = client.get(f"{BASE}/stats", params={"group_by": "source", **params})
    return {r["key"]: r["items"] for r in res.json()["rows"]}


def test_own_votes_are_the_default(client, own, filed):  # AC-45, AC-46  # noqa: F811
    assert _sources(client) == {"vds": 6}
    assert _sources(client, source="all") == {"vds": 6, FILING_SOURCE: 1}
    assert _sources(client, source=FILING_SOURCE) == {FILING_SOURCE: 1}


def test_the_filing_is_the_default_without_own_votes(client, filed):  # AC-47, AC-95  # noqa: F811
    assert _sources(client) == {FILING_SOURCE: 1}
    line = _votes(client)["items"][0]
    assert line["against_management"] and (line["area"], line["guidelines"]) == (None, [])


def test_published_reason_comes_with_our_expectation(client, own):  # AC-48, AC-49  # noqa: F811
    assert _votes(client, q="clawback")["total"] == 0
    body = _votes(client, q="claw-back")
    line = body["items"][0]
    assert body["total"] == 1 and line["rationale"] == PAY
    assert line["area"] == "pay" and line["guidelines"] == [{"id": "pay.performance_alignment", "section": "2.1.2", "expects": CLAWBACK}]


def test_without_a_section_the_guideline_is_derived(client, own):  # AC-50, AC-51  # noqa: F811
    john = _votes(client, q="John Doe")["items"][0]
    assert (john["area"], john["rationale"], john["issue"]) == ("board", None, "Election: John Doe")
    assert [(g["id"], g["section"]) for g in john["guidelines"]] == [("board", None)]
    climate = _votes(client, q="climate lobbying")["items"][0]
    assert (climate["pillar"], climate["topic"], climate["rationale"]) == ("E", "Climate and nature transition", CLIMATE)
    assert [(g["id"], g["section"]) for g in climate["guidelines"]] == [("climate.shareholder_proposals", None)]


def test_guidelines_route(client):  # AC-53  # noqa: F811
    rows = {g["id"]: g for g in client.get(f"{BASE}/guidelines").json()}
    assert rows["board"]["name"] == "Board composition" and rows["pay.severance"]["expects"].startswith("No excessive special payments")


@pytest.mark.parametrize(
    ("params", "total"),
    [
        ({"area": "pay"}, 1), ({"guideline": "pay.performance_alignment"}, 1), ({"month": 6}, 2), ({"vote": "against"}, 2), ({"pillar": "E"}, 1),
        ({"topic": "Climate and nature transition"}, 1), ({"company": "DE0000000011"}, 4), ({"area": "board", "pillar": "E"}, 0),
        ({"area": ["pay", "board"], "against_only": True}, 2),
    ],
)  # fmt: skip
def test_filters(client, own, params, total):  # AC-54, AC-97, AC-123  # noqa: F811
    assert _votes(client, **params)["total"] == total
    assert client.get(f"{BASE}/stats", params={"group_by": "year", **params}).json()["totals"]["items"] == total


def test_filter_by_meeting_type(client, own):  # AC-123  # noqa: F811
    with transaction(own) as s:
        s.execute(update(VoteMeetingModel).where(VoteMeetingModel.issuer_name == "Beta Inc").values(meeting_type="Special"))
    body = _votes(client, meeting_type="Special")
    assert body["total"] == 2 and {(i["company"], i["meeting_type"]) for i in body["items"]} == {("Beta Inc", "Special")}


def test_a_label_filter_takes_more_ids_than_a_statement_has_parameters(own):  # AC-126
    with transaction(own) as s:
        ids = vote_index.matching_items(s, pillar=["G"], topic=[], area=[], guideline=[])
        assert count_items(s, VoteFilter(item_ids=ids + [f"x{n}" for n in range(70_000)])) == 5


def test_sort(client, own):  # AC-98  # noqa: F811
    assert [i["company"] for i in _votes(client, sort="company", desc=True)["items"]][:2] == ["Beta Inc", "Beta Inc"]
    assert _votes(client, sort="company")["items"][0]["company"] == "Alpha AG"
    items = [i["description"] for i in _votes(client, sort="item")["items"]]
    assert items == sorted(items, key=lambda t: t.strip("=").casefold()) or items[0].startswith("=")
    assert [i["vote"] for i in _votes(client, sort="vote")["items"]] == ["against"] * 2 + ["for"] * 4
    assert client.get(BASE, params={"sort": "bogus"}).status_code == 422
    assert [client.get(BASE, params={"month": m}).status_code for m in (0, 1, 12, 13)] == [422, 200, 200, 422]


def test_companies_sort_by_letter_not_by_capitals(client, own):  # AC-83  # noqa: F811
    _add_meeting(own, "vds", ["1"])
    with transaction(own) as s:
        s.execute(update(VoteMeetingModel).where(VoteMeetingModel.meeting_id == "m").values(issuer_name="bAKER plc"))
    names = [i["company"] for i in _votes(client, sort="company")["items"]]
    assert list(dict.fromkeys(names)) == ["Alpha AG", "bAKER plc", "Beta Inc"]


def test_agenda_order_reads_numbers_by_value(client, pg):  # AC-96  # noqa: F811
    _add_meeting(pg, "vds", ["10", "2", None, "4.10", "4.2", "4.2b", "4.2a"])
    expected = ["2", "4.2", "4.2a", "4.2b", "4.10", "10", None]
    assert [i["item_number"] for i in _votes(client)["items"]] == expected
    rows = list(csv.reader(io.StringIO(client.get(f"{BASE}/export", params={"format": "csv"}).content.decode("utf-8-sig"))))
    assert [r[4] or None for r in rows[1:]] == expected


HEADER = ["Meeting date", "Company", "ISIN", "Country", "Item no.", "Item", "Category", "Proposed by", "Management", "Our vote",
          "Against management", "Published reason", "Guideline", "Our guideline expects"]  # fmt: skip


def test_export_is_readable(client, own):  # AC-55, AC-56, AC-57, AC-124  # noqa: F811
    content = client.get(f"{BASE}/export", params={"format": "csv"}).content
    assert content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    assert rows[0] == HEADER and len(rows) == 7
    pay = next(r for r in rows if r[5] == "Approve remuneration report")
    assert pay == ["2025-05-01", "Alpha AG", "DE0000000011", "Germany", pay[4], "Approve remuneration report", "Say on pay", "Management", "For",
                   "Against", "Yes", PAY, "Pay-for-performance alignment", CLAWBACK]  # fmt: skip
    john = next(r for r in rows if r[5] == "Elect John Doe as director")
    assert john[11:13] == ["", "Board composition (derived)"]
    sheet = load_workbook(io.BytesIO(client.get(f"{BASE}/export", params={"format": "xlsx"}).content))["Votes"]
    assert [[c or "" for c in r] for r in sheet.iter_rows(values_only=True)] == rows


def test_report_names_what_it_counts(client, own, filed):  # AC-99  # noqa: F811
    def source(**params):
        book = load_workbook(io.BytesIO(client.get(f"{BASE}/report", params={"format": "xlsx", **params}).content))
        return book["Summary"]["B3"].value

    assert [source(), source(source="all"), source(source="vds")] == ["Own votes", "All", "vds"]


def test_labels_follow_a_changed_vote(own):
    def pay_items():
        with transaction(own) as s:
            return vote_index.stamp(s), len(vote_index.matching_items(s, pillar=[], topic=[], area=[], guideline=["pay.performance_alignment"]))

    before = pay_items()
    assert before[1] == 1 and pay_items() == before
    with transaction(own) as s:
        s.execute(update(VoteDecisionModel).where(VoteDecisionModel.rationale == PAY).values(rationale="Against - 2.4.3. A vote AGAINST is warranted."))
    after = pay_items()
    assert after[0] != before[0] and after[1] == 0


def test_a_reason_does_not_move_an_item_to_another_category(pg, tmp_path):  # AC-122
    assert classify("Approve the articles amendment", "for") == ("issuer", "CORPORATE GOVERNANCE")
    _fixture(tmp_path)
    ballots = tmp_path / "ballots_2025.jsonl"
    ballots.write_text(ballots.read_text(encoding="utf-8").replace("3.2.8 clawback missing", "Against - 9.1. A shareholder proposal would be better."), encoding="utf-8")
    with transaction(pg) as s:
        load_vds(s, tmp_path, years=[2025], customer_id=1)
        item = s.query(VoteItemModel).filter_by(description="Approve remuneration report").one()
        assert (item.proponent, item.categories) == ("issuer", ["SECTION 14A SAY-ON-PAY VOTES"])


def test_export_joins_several_guidelines(client, pg):  # AC-124  # noqa: F811
    _add_meeting(pg, "vds", ["1"])
    with transaction(pg) as s:
        s.get(VoteDecisionModel, "m:1").rationale = "Against - 1.1.12. Not independent.\n1.1.9. Overboarded."
    _, row = csv.reader(io.StringIO(client.get(f"{BASE}/export", params={"format": "csv"}).content.decode("utf-8-sig")))
    names, expects = (vote_labels.GUIDELINES[i][0] for i in ("board.committee_independence", "board.overboarding")), (vote_labels.SECTIONS[n]["expects"] for n in ("1.1.12", "1.1.9"))
    assert row[12:] == ["; ".join(names), "; ".join(expects)]
