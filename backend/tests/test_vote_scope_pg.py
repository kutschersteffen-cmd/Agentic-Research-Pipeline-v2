"""Ask ARP vote answers, slice 1 (spec ask-voting-answers): link-meetings, company names in the vote read, scope,
by-year and notable figures, the empty VDS warning and the brief."""

from __future__ import annotations

from datetime import UTC, datetime
from itertools import count
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from typer.testing import CliRunner

from arp.api.auth import current_user
from arp.api.main import app
from arp.cli import app as cli
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.postgres_models import VdsMeetingModel, VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction

_n = count(1)


@pytest.fixture
def client(pg, monkeypatch):
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_SKIP_CUTOVER_CHECK", "1")
    get_settings.cache_clear()
    wire()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer", roles=[])
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def _company(s, name, **ids) -> SimpleNamespace:
    c = m.Company(name=name)
    s.add(c)
    s.flush()
    for scheme, value in ids.items():
        s.add(m.CompanyIdentifier(company_id=c.id, scheme=scheme.upper(), value=value))
    return SimpleNamespace(id=c.id)  # the row is detached once the transaction ends


def _meeting(s, issuer, day="2025-06-01", isin=None, cusip=None, company=None, source="t") -> str:
    mid = f"mtg{next(_n)}"
    y, mo, d = map(int, day.split("-"))
    s.add(VoteMeetingModel(meeting_id=mid, source=source, external_id=mid, issuer_name=issuer, isin=isin, cusip=cusip,
                           meeting_date=datetime(y, mo, d, tzinfo=UTC), company_uuid=company.id if company else None))
    s.flush()
    return mid


def _item(s, meeting, cats=("COMPENSATION",), proponent="issuer", votes=(("for", False),), desc="Item") -> str:
    iid = f"it{next(_n)}"
    s.add(VoteItemModel(item_id=iid, source="t", external_id=iid, meeting_id=meeting, description=desc, categories=list(cats),
                        proponent=proponent, management_recommendation="for"))
    s.flush()
    for i, (vote, against) in enumerate(votes):
        did = f"vote_{iid}_{i}"
        s.add(VoteDecisionModel(decision_id=did, source="t", external_id=did, item_id=iid, vote=vote, against_management=against))
    return iid


def _votes(client, **body):
    res = client.post("/api/semantic/query/votes", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def _link(apply=True):
    return CliRunner().invoke(cli, ["stewardship", "link-meetings", *(["--apply"] if apply else [])])


def _uuid_of(pg, meeting_id):
    with transaction(pg) as s:
        return s.get(VoteMeetingModel, meeting_id).company_uuid


def test_link_meetings_isin_cusip_merge_and_untouched(client, pg):
    with transaction(pg) as s:
        c = _company(s, "C", isin="US0000000001")
        d = _company(s, "D", cusip="123456789")
        b = _company(s, "B", isin="US0000000002")
        a = _company(s, "A")
        s.add(m.CompanyIdentifier(company_id=a.id, scheme="MERGED_INTO", value=str(b.id).upper()))
        e, f = _company(s, "E"), _company(s, "F", isin="US0000000003")
        ids = [_meeting(s, "x", isin="US0000000001"), _meeting(s, "x", isin="ZZ", cusip="123456789"),
               _meeting(s, "x", isin="US0000000002"), _meeting(s, "x", isin="US0000000003", company=e),
               _meeting(s, "x", isin="NOPE", cusip="NOPE")]
        want = [c.id, d.id, a.id, e.id, None]
    res = _link(apply=False)
    assert res.output.splitlines() == ["linked 3 of 4 unlinked meetings", "unmatched 1"]
    assert [_uuid_of(pg, i) for i in ids] == [None, None, None, e.id, None]
    res = _link()
    assert res.output.splitlines() == ["linked 3 of 4 unlinked meetings", "unmatched 1", "applied"]
    assert [_uuid_of(pg, i) for i in ids] == want
    assert f.id != e.id  # the already linked meeting keeps E although its ISIN belongs to F


def test_votes_by_name_whole_words_union_and_scope(client, pg):
    with transaction(pg) as s:
        apple = _company(s, "Apple Inc.")
        pine = _company(s, "Pineapple Corp")
        ctso = _company(s, "Contoso Plc")
        msft = [_meeting(s, "MICROSOFT CORPORATION"), _meeting(s, "MICROSOFT CORPORATION", "2024-06-01")]
        _item(s, msft[0]); _item(s, msft[0], votes=(("against", True),)); _item(s, msft[1])  # noqa: E702
        a = _meeting(s, "Apple Inc.", company=apple)
        _item(s, a); _item(s, a)  # noqa: E702
        _item(s, _meeting(s, "Apple Hospitality REIT"))
        _item(s, _meeting(s, "Pineapple Corp", company=pine))
        _item(s, _meeting(s, "CTSO HOLDINGS", company=ctso))
    body = _votes(client, companies=["Microsoft"], summary_only=True)
    assert (body["summary"]["total_items"], body["summary"]["meetings_count"]) == (3, 2)
    assert body["scope"]["companies"] == [{"query": "Microsoft", "matched_issuers": ["MICROSOFT CORPORATION"], "meetings": 2}]
    assert _votes(client, companies=["Contoso"])["summary"]["meetings_count"] == 1
    assert _votes(client, companies=["Apple"])["scope"]["companies"][0]["matched_issuers"] == ["Apple Hospitality REIT", "Apple Inc."]
    both = _votes(client, companies=["Microsoft"], company_ids=[str(apple.id)])
    assert (both["summary"]["total_items"], both["summary"]["meetings_count"]) == (5, 3)
    none = _votes(client, companies=["Zzyzx"])
    assert none["summary"]["total_items"] == 0 and none["provenance"]["warnings"] == ['No votes found for "Zzyzx".']
    assert client.post("/api/semantic/query/votes", json={"companies": [f"n{i}" for i in range(11)]}).status_code == 422


def test_governance_covers_every_governance_category(client, pg):
    cats = ("DIRECTOR ELECTIONS", "SECTION 14A SAY-ON-PAY VOTES", "AUDIT-RELATED", "COMPENSATION", "CAPITAL STRUCTURE",
            "SHAREHOLDER RIGHTS AND DEFENSES", "CORPORATE GOVERNANCE")
    with transaction(pg) as s:
        meeting = _meeting(s, "Meta Platforms, Inc.")
        for cat in (*cats, "ENVIRONMENT OR CLIMATE", "OTHER SOCIAL ISSUES"):
            _item(s, meeting, cats=(cat,))
    for typed in ("governance", "Governance"):
        assert _votes(client, companies=["Meta"], category=typed)["summary"]["by_category"] == dict.fromkeys(cats, 1)
    assert _votes(client, companies=["Meta"], category="corporate governance")["summary"]["by_category"] == {"CORPORATE GOVERNANCE": 1}


def test_house_votes_win_over_the_public_fund_filing(client, pg):
    with transaction(pg) as s:
        filing = _meeting(s, "Alpha Corp", source="npx_urth_demo")
        _item(s, filing)
        only_filing = _meeting(s, "Beta Corp", source="npx_urth_demo")
        _item(s, only_filing)
        house = _meeting(s, "Alpha Corp", source="vds")
        _item(s, house, votes=(("withhold", True),))
    both = _votes(client, companies=["Alpha", "Beta"])
    assert [(r["meeting_id"], r["vote"]) for r in both["rows"]] == [(house, "withhold")]
    assert (both["summary"]["against_count"], both["summary"]["withhold_count"]) == (0, 1)
    assert both["summary"]["against_management_by_company"] == {"Alpha Corp": 1}
    assert both["voted_by"] == ["our own funds"]
    assert both["provenance"]["warnings"] == ['No votes found for "Beta".']
    beta = _votes(client, companies=["Beta"])
    assert beta["summary"]["total_items"] == 1 and "not our own funds" in beta["voted_by"][0]


def test_more_votes_than_postgres_takes_as_parameters(client, pg):
    with transaction(pg) as s:
        meeting = _meeting(s, "Alpha Corp")
        s.execute(text("INSERT INTO vote_items (item_id, source, external_id, meeting_id, description, categories) "
                       "SELECT 'big' || i, 't', 'big' || i, :m, 'Item', '{}' FROM generate_series(1, 65536) i"), {"m": meeting})
    assert _votes(client, summary_only=True)["summary"]["total_items"] == 65536


def test_votes_dates_year_figures_and_decisions(client, pg):
    with transaction(pg) as s:
        old = _meeting(s, "Tesla, Inc.", "2024-06-13")
        new = _meeting(s, "Tesla, Inc.", "2025-06-12")
        _item(s, old, cats=("COMPENSATION",), votes=(("against", True),))
        _item(s, old); _item(s, old)  # noqa: E702
        _item(s, new, cats=("COMPENSATION",), proponent="shareholder", votes=(("for", False), ("against", True)), desc="x" * 400)
        _item(s, new, cats=("AUDIT-RELATED",), votes=(("against", True),))
        two = _item(s, new, votes=(("against", False), ("for", True)))  # last decision for, any decision against management
        _other = _meeting(s, "Other", "2024-01-01")
    body = _votes(client, companies=["Tesla"], date_from="2025-01-01", date_to="2025-12-31", summary_only=True)
    assert body["summary"]["total_items"] == 3
    assert body["scope"] == {"companies": [{"query": "Tesla", "matched_issuers": ["Tesla, Inc."], "meetings": 1}],
                             "date_from": "2025-01-01", "date_to": "2025-12-31", "category": None}
    full = _votes(client, companies=["Tesla"])
    summ = full["summary"]
    assert summ["by_year"] == {"2024": {"items": 3, "against_management": 1, "against_management_pct": 33.33},
                               "2025": {"items": 3, "against_management": 3, "against_management_pct": 100.0}}
    assert summ["against_management_pct"] == 66.67
    assert summ["against_management_by_category"] == {"COMPENSATION": 3, "AUDIT-RELATED": 1}
    assert summ["notable"][0]["meeting_date"].startswith("2025") and len(summ["notable"][0]["description"]) <= 200
    assert [n["meeting_date"][:4] for n in summ["notable"]] == ["2025", "2025", "2025", "2024"]
    by_item = {r["item_id"]: r for r in full["rows"]}
    assert (by_item[two]["vote"], by_item[two]["against_management"]) == ("for", True)
    assert summ["for_count"] + summ["against_count"] == 6
    only = _votes(client, companies=["Tesla"], against_management_only=True)
    assert only["summary"]["total_items"] == 4 and all(r["against_management"] for r in only["rows"])
    miss = _votes(client, companies=["Tesla"], date_from="2026-01-01")
    assert miss["scope"]["companies"][0]["matched_issuers"] == [] and miss["provenance"]["warnings"] == ['No votes found for "Tesla".']


def test_company_ids_still_count_only_their_meetings(client, pg):
    with transaction(pg) as s:
        c = _company(s, "C")
        first, second = _meeting(s, "C", company=c), _meeting(s, "C", "2024-01-01", company=c)
        _item(s, first); _item(s, first); _item(s, second); _item(s, second)  # noqa: E702
        _item(s, _meeting(s, "Other"))
    body = _votes(client, company_ids=[str(c.id)], summary_only=True)
    assert (body["summary"]["total_items"], body["summary"]["meetings_count"]) == (4, 2)
    assert body["scope"]["companies"] == []


def test_vds_empty_warning(client, pg):
    from arp.domains.stewardiq.semantic import VDS_EMPTY_WARNING

    def warnings():
        a = client.post("/api/semantic/query/vds-voting", json={"view": "overview"})
        b = client.post("/api/semantic/query/vds-benchmarks", json={"view": "company_timeline", "company_name": "X"})
        assert a.status_code == b.status_code == 200
        return a.json()["provenance"]["warnings"], b.json()["provenance"]["warnings"]

    assert warnings() == ([VDS_EMPTY_WARNING], [VDS_EMPTY_WARNING])
    with transaction(pg) as s:
        s.add(VdsMeetingModel(meeting_id=1, customer_id=1, year=2025, company_name="X"))
    assert warnings() == ([], [])


def test_brief_drops_zero_counts_and_lists_notable(client, pg):
    with transaction(pg) as s:
        meetings = [_meeting(s, f"Issuer {i}", f"2025-0{i + 1}-01") for i in range(5)]
        for mid in meetings:
            _item(s, mid, votes=(("against", True),))
    body = client.post("/api/semantic/query/stewardship-brief", json={}).json()
    text = body["answer_text"]
    assert "**5** proxy votes" in text and "**0**" not in text.split("proxy votes")[0] and "**0** overrides" not in text
    assert "**0** stewardship engagements" not in text
    assert [r["issuer"] for r in body["rows"]] == [f"Issuer {i}" for i in (4, 3, 2, 1, 0)]
    assert body["rows"][0]["vs_management"] == "Against" and body["rows"][0]["date"].startswith("2025-05")
    assert "0 policy overrides" not in text
    named = client.post("/api/semantic/query/stewardship-brief", json={"companies": ["Issuer 2"]}).json()
    assert named["summary"]["votes_total"] == 1
    none = client.post("/api/semantic/query/stewardship-brief", json={"companies": ["Zzyzx"]}).json()
    assert none["provenance"]["warnings"] == ['No votes found for "Zzyzx".'] and none["summary"]["active_engagements"] == 0


def test_router_prompt_names_today():
    from arp.agent.router import user_prompt

    assert f"Today: {datetime.now(UTC).date().isoformat()}" in user_prompt("q", {}, []).splitlines()


def test_load_npx_links_new_meetings(pg, monkeypatch):
    from pathlib import Path

    from arp.stewardship.npx_load import load_npx

    with transaction(pg) as s:
        toyota = _company(s, "Toyota", isin="JP3633400001")
    load_npx(Path(__file__).parent / "fixtures" / "npx", pg)
    with transaction(pg) as s:
        linked = {x.isin: x.company_uuid for x in s.query(VoteMeetingModel).all()}
    assert linked["JP3633400001"] == toyota.id and linked["US0378331005"] is None
