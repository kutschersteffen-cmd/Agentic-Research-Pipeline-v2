"""Ask ARP vote answers, slice 1 (spec ask-voting-answers): link-meetings, company names in the vote read, scope,
by-year and notable figures and the brief."""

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
from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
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


def _reason(s, item, text):
    s.flush()
    s.get(VoteDecisionModel, f"vote_{item}_0").rationale = text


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
    assert _votes(client, companies=["Apple"])["scope"]["companies"][0]["matched_issuers"] == ["Apple Inc."]
    both = _votes(client, companies=["Microsoft"], company_ids=[str(apple.id)])
    assert (both["summary"]["total_items"], both["summary"]["meetings_count"]) == (5, 3)
    none = _votes(client, companies=["Zzyzx"])
    assert none["summary"]["total_items"] == 0 and none["provenance"]["warnings"] == ['No votes found for "Zzyzx".']
    assert client.post("/api/semantic/query/votes", json={"companies": [f"n{i}" for i in range(11)]}).status_code == 422


def test_a_name_means_the_company_it_fits_best(client, pg):
    with transaction(pg) as s:
        apple = _company(s, "Apple Inc.")
        reit = _company(s, "Apple Hospitality REIT, Inc.")
        alphabet = _company(s, "ALPHABET INC-CL A", isin="US02079K3059")
        for issuer, company in (("APPLE INC.", apple), ("Apple Hospitality REIT, Inc.", reit), ("Alphabet Inc.", alphabet),
                                ("Exxon Mobil Corporation", _company(s, "EXXONMOBIL CORP")), ("Siemens AG", None), ("Siemens Energy AG", None)):
            _item(s, _meeting(s, issuer, company=company))
    for typed, issuer in (("Apple", "APPLE INC."), ("Apple Hospitality", "Apple Hospitality REIT, Inc."), ("Google", "Alphabet Inc."),
                          ("Exxon", "Exxon Mobil Corporation"), ("Siemens", "Siemens AG")):
        assert _votes(client, companies=[typed])["scope"]["companies"][0]["matched_issuers"] == [issuer], typed


def test_governance_leaves_out_our_proposals_on_other_matters(client, pg):
    rights = ("SHAREHOLDER RIGHTS AND DEFENSES",)
    with transaction(pg) as s:
        house, filing = _meeting(s, "Meta Platforms, Inc.", source="vds"), _meeting(s, "Other Corp", source="npx_urth_demo")
        for desc in ("Report on Use of Artificial Intelligence", "Report on Child Safety and Harm Reduction", "Require Independent Board Chair",
                     "Approve Recapitalization Plan for all Stock to Have One-vote per Share"):
            _item(s, house, cats=rights, proponent="shareholder", desc=desc, votes=(("for", True),))
        _item(s, house, cats=("CORPORATE GOVERNANCE",), desc="Ratify Ernst & Young LLP as Auditors", votes=(("against", True),))
        _item(s, filing, cats=rights, proponent="shareholder", desc="Report on Use of Artificial Intelligence")
    summary = _votes(client, companies=["Meta"], category="governance")["summary"]
    assert (summary["total_items"], summary["not_governance_count"]) == (3, 2)
    assert summary["by_subject"] == [
        {"company": "Meta Platforms, Inc.", "subject": "shareholder_proposals", "items": 2, "against_management": 2},
        {"company": "Meta Platforms, Inc.", "subject": "auditor", "items": 1, "against_management": 1}]
    assert _votes(client, companies=["Meta"])["summary"]["total_items"] == 5  # without the word governance nothing is left out
    filed = _votes(client, companies=["Other"], category="governance")["summary"]
    assert (filed["total_items"], filed["not_governance_count"]) == (1, 0)  # the filing's categories are the filer's own


def test_the_answer_is_written_without_a_model(client, pg):
    from arp.agent.vote_answer import sentence

    with transaction(pg) as s:
        meeting = _meeting(s, "Apple Inc.", "2025-02-25", source="vds")
        _item(s, meeting, cats=("DIRECTOR ELECTIONS",), desc="Elect Director Tim Cook", votes=(("against", True),))
        _item(s, meeting, cats=("DIRECTOR ELECTIONS",), desc="Elect Director Wanda Austin")
        _item(s, meeting, cats=("SHAREHOLDER RIGHTS AND DEFENSES",), proponent="shareholder", desc="Report on Use of Artificial Intelligence")
    found = _votes(client, companies=["Apple", "Zzyzx"], category="governance")
    assert sentence("Wie haben wir bei Apple zu Governance abgestimmt?", found) == (
        "**1 von 2 Stimmen zu Governance gingen gegen die Empfehlung des Managements (50,0 %)** (Hauptversammlungen: 1, 2025-02-25)."
        "\n\n- **Apple Inc.**: 1 von 2 gegen das Management (Wahl der Direktoren 1 von 2)"
        "\n\nKeine Stimmen gefunden für: Zzyzx."
        "\n\nNicht mitgezählt: 1 Aktionärsantrag zu einem anderen Thema, etwa KI-Berichte oder Kinderschutz.")
    assert sentence("How did we vote at Apple?", found).startswith("**1 of 2 votes on Governance went against management's recommendation (50.0%)**")
    assert sentence("How did we vote?", _votes(client, companies=["Zzyzx"])) is None


def test_the_reason_of_our_votes_is_counted_and_told(client, pg):
    from arp.agent.vote_answer import sentence

    far = "Against - 1.1.9. Overboarded. " + "x" * 400 + "\n\n"  # the row shows the first 400 characters, the count reads all
    with transaction(pg) as s:
        meeting = _meeting(s, "Apple Inc.", "2025-02-25", source="vds")
        for name, vote, reason in (("Art Levinson", "against", far + "1.1.12. A non-independent member on the Audit Committee."),
                                   ("Alex Gorsky as Director", "against", "Against - 1.1.11.a. The board is not sufficiently independent."),
                                   ("Ron Sugar", "against", "Against - 1.1.9. Overboarded."), ("Sue Wagner", "against", None),
                                   ("Tim Cook", "for", "For - 1.1.11.a. Considered.")):
            item = _item(s, meeting, cats=("DIRECTOR ELECTIONS",), desc=f"Elect Director {name}", votes=((vote, vote == "against"),))
            _reason(s, item, reason)
    found = _votes(client, companies=["Apple"], reason="independence")
    assert [r["description"] for r in found["rows"]] == ["Elect Director Art Levinson", "Elect Director Alex Gorsky as Director"]
    counts = {"votes": 5, "against_management": 4, "with_published_reason": 3, "items": 2}
    assert found["summary"]["reason"] == {
        "reason": "independence", "subjects": ["elections"], **counts, "without_published_reason": 1, "by_year": {"2025": counts},
        "guidelines": ["More than half of the board is independent; at controlled companies and in emerging markets at least a third.",
                       "Independent members make up at least half of the audit, remuneration and nomination committees."],
        "companies": [{"company": "Apple Inc.", **counts, "parts": {"board": 1, "committees": 1},
                       "candidates": {"2025-02-25": ["Alex Gorsky", "Art Levinson"]}}]}
    assert sentence("Wie haben wir bei Apple zur Unabhängigkeit der Boards abgestimmt?", found) == """\
**2 von 3 begründeten Stimmen gegen das Management nennen mangelnde Unabhängigkeit als Grund** (Thema: Wahl der Direktoren). Für 1 weitere ist kein Grund gespeichert.

## Vergleich

| Unternehmen | Gegen das Management | Davon begründet | Mangelnde Unabhängigkeit |
| --- | --- | --- | --- |
| Apple Inc. | 4 von 5 | 3 | 2 |

## Wen es betrifft

- **Apple Inc.** (Board 1, Ausschüsse 1): 2025: Alex Gorsky, Art Levinson

## Unsere Regel

- Mehr als die Hälfte des Boards ist unabhängig, bei kontrollierten Unternehmen und in Schwellenländern mindestens ein Drittel.
- Unabhängige Mitglieder stellen mindestens die Hälfte des Prüfungs-, Vergütungs- und Nominierungsausschusses.

## Gründe der Gegenstimmen

| Grund | Stimmen | Einziger Grund |
| --- | --- | --- |
| Zu viele Mandate | 2 | 1 |
| Board nicht unabhängig genug | 1 | 1 |
| Ausschuss nicht unabhängig genug | 1 | 0 |

Gezählt sind alle 4 Stimmen gegen das Management in dieser Auswahl. Eine Stimme kann mehrere Gründe nennen. Ohne gespeicherten Grund: 1."""
    none = _votes(client, companies=["Apple"], reason="attendance")
    assert sentence("How did we vote at Apple on attendance?", none).startswith("**0 of 3 votes against management with a stored reason name meeting attendance**")
    assert _votes(client, companies=["Apple"])["summary"]["reason"] is None


def test_directors_are_named_by_the_years_they_share_and_the_years_are_compared():
    from arp.agent.counted import plain
    from arp.agent.vote_answer import _reason

    count = {"votes": 4, "against_management": 3, "with_published_reason": 3, "items": 2}
    company = {"company": "Acme", **count, "parts": {"chair_and_ceo": 2}, "candidates": {"2025-05-01": ["B Bee", "A Ant"], "2026-05-01": ["A Ant"]}}
    text = plain("\n".join(_reason({"reason": {"reason": "independence", "subjects": ["elections"], **count, "without_published_reason": 0, "guidelines": [],
                                         "by_year": {"2024": {**count, "with_published_reason": 0}, "2025": count, "2026": count}, "companies": [company]}}, german=False)))
    assert "- **Acme** (combined chair and CEO 2): 2025 and 2026: A Ant; 2025: B Bee" in text
    assert text.endswith("| 2025 | 3 of 4 | 3 | 2 |\n| 2026 | 3 of 4 | 3 | 2 |") and "| 2024 |" not in text  # 2024 has no reasons to count


def test_the_report_has_the_charts_in_the_language_of_the_question():
    from arp.agent.vote_answer import report

    count = {"votes": 4, "against_management": 3, "with_published_reason": 3, "items": 2}
    companies = [{"company": c, **count, "parts": {}, "candidates": {}} for c in ("Acme", "Bee")]
    result = {"summary": {"reason": {"reason": "independence", "subjects": ["elections"], **count, "by_year": {"2025": count}, "companies": companies}}}
    assert report("Wie haben wir bei Acme und Bee zur Unabhängigkeit abgestimmt?", result) == {"language": "de", "charts": [
        {"heading": "Vergleich", "kind": "bar", "columns": ["Unternehmen", "Gegen das Management", "Stimmen", "Davon begründet", "Mangelnde Unabhängigkeit"],
         "rows": [["Acme", 3, 4, 3, 2], ["Bee", 3, 4, 3, 2]], "plotted": [3, 4]}]}  # one year is no trend
    assert report("How did we vote at Acme and Bee on independence?", result)["charts"][0]["heading"] == "Comparison"
    assert report("How did we vote at Acme?", {"summary": {"reason": None}}) is None


@pytest.mark.parametrize(("question", "language"), [
    ("Executive Summary zur Unabhängigkeit der Boards in English", "English"), ("How did we vote at Apple on independence, auf Deutsch?", "German"),
    ("Largest holdings in German companies", "English"), ("Zeige Stimmen bei Apple", "German"), ("Our votes at Apple", "English")])
def test_the_answer_has_the_language_asked_for_or_of_the_question(question, language):
    from arp.agent import vote_summary

    assert vote_summary.language(question) == language


def test_every_rule_the_answer_may_quote_has_a_german_text():
    from arp.agent.vote_answer import _EXPECTED
    from arp.domains.stewardiq import vote_labels

    quoted = {vote_labels.SECTIONS[s]["expects"] for parts in vote_labels._REASONS.values() for named in parts.values() for s in named}
    assert quoted == set(_EXPECTED)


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


def test_a_group_name_counts_every_issuer_that_starts_with_it(client):
    """"Toyota" names several registry companies: an issuer without a registry link must not drop out unseen. "Ford" names one."""
    with transaction() as s:
        for registered, issuers in ((("TOYOTA MOTOR CORP", "TOYOTA TSUSHO CORP"), ("Toyota Motor Corp.", "Toyota Tsusho Corp.", "Toyota Industries Corp.")),
                                    (("FORD MOTOR CO",), ("Ford Motor Company", "Ford Otomotiv Sanayi AS"))):
            companies = [_company(s, name) for name in registered]
            for i, issuer in enumerate(issuers):
                _item(s, _meeting(s, issuer, company=companies[i] if i < len(companies) else None))
    found = {c["query"]: c["matched_issuers"] for c in _votes(client, companies=["Toyota", "Ford"])["scope"]["companies"]}
    assert found == {"Toyota": ["Toyota Industries Corp.", "Toyota Motor Corp.", "Toyota Tsusho Corp."], "Ford": ["Ford Motor Company"]}
