"""The Security Master (spec data-hub, slice 3): AC-50 to AC-57, AC-85, AC-102 to AC-104, AC-109."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arp.api.auth import current_user
from arp.api.main import app
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.change_journal import RELEASE, recording
from arp.db.postgres_models import CompanyModel
from arp.db.session import transaction
from arp.domains.data_hub.master.suggest import issuer_key
from arp.domains.data_hub.master.twice import names_apart
from arp.domains.data_hub.states.store import BEING_WRITTEN, start_writing
from tests.data_hub_helpers import APPROVER, data_hub, holdings_file
from tests.data_hub_helpers import SIEMENS as HUB_SIEMENS
from tests.test_change_journal_pg import _rows
from tests.test_company_merge_fixes import _fact, db  # noqa: F401

ANA = Principal(user_id="ana", name="Ana", role="analyst", roles=["holdings_reader"])
KR_SHARE, KR_RIGHT = "KR7005930003", "KR7000660001"
SAP, SIEMENS, APPLE, MICROSOFT = "DE0007164600", "DE0007236101", "US0378331005", "US5949181045"
MASTER = "/api/data-hub/master"


@pytest.fixture
def client(db):  # noqa: F811
    app.dependency_overrides[current_user] = lambda: ANA
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)


def _company(s, name, isin=None, country=None, sector=None):
    company = m.Company(name=name, country=country, sector=sector)
    s.add(company)
    s.flush()
    if isin:
        s.add(m.CompanyIdentifier(company_id=company.id, scheme="ISIN", value=isin))
        s.flush()
    return company.id


def _hold(s, security_id, name, isin=None, company=None, value=100.0, asset_class="equity", as_of="2026-11-30"):
    s.execute(text("INSERT INTO portfolios (portfolio_id, name, tags) VALUES ('p1', 'World Fund', '{}') ON CONFLICT DO NOTHING"))
    s.execute(text("""INSERT INTO securities (security_id, isin, name, asset_class, currency, company_uuid) VALUES (:s, :i, :n, :a, 'EUR', :c)
                      ON CONFLICT DO NOTHING"""), {"s": security_id, "i": isin, "n": name, "a": asset_class, "c": company})
    s.execute(text("""INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, isin, company_id, currency, market_value_eur)
                      VALUES ('portfolio', 'p1', :s, :d, :i, :c, 'EUR', :v)"""),
              {"s": security_id, "d": as_of, "i": isin, "c": company, "v": value})


@pytest.fixture
def alpha(db):  # noqa: F811
    """AC-50: a right without a company beside the share of its issuer."""
    with transaction(db) as s:
        company = _company(s, "Alpha Biologics", KR_SHARE, "KR")
        _hold(s, "share", "Alpha Biologics Co", KR_SHARE, company, 1000)
        _hold(s, "right", "Right, Alpha Biologics", KR_RIGHT, value=50)
    return str(company)


@pytest.fixture
def twins(db):  # noqa: F811
    """AC-53: Beta twice in different countries, Gamma twice with nothing that tells them apart."""
    with transaction(db) as s:
        return {
            "beta_se": str(_company(s, "Beta", SAP, "Sweden", "Financials")), "beta_us": str(_company(s, "Beta", APPLE, "United States", "Energy")),
            "gamma": str(_company(s, "Gamma", SIEMENS, "DE")), "gamma_2": str(_company(s, "Gamma", MICROSOFT)),
        }


def _get(client, path, **params):
    answer = client.get(f"{MASTER}{path}", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _post(client, path, status=201, **body):
    answer = client.post(f"{MASTER}{path}", json=body)
    assert answer.status_code == status, answer.text
    return answer.json()


def _undo(client, change, status=200):
    answer = client.post(f"/api/data-hub/changes/{change['change_id']}/undo")
    assert answer.status_code == status, answer.text
    return answer.json()


def _open(client):
    return [r["security_id"] for r in _get(client, "/unmatched")["rows"]]


# --- to match ---


@pytest.mark.parametrize("name", ["Right, Alpha Biologics Co.", "Alpha Biologics Subscription Rights", "ALPHA BIOLOGICS CO LTD ADR", "Alpha Biologics Corp Wts"])
def test_the_issuer_in_a_security_name(name):
    assert issuer_key(name) == "alpha biologics"


def test_the_id_an_import_makes_up_from_the_isin_is_no_company(db, client, alpha):  # noqa: F811
    with transaction(db) as s:
        s.add(CompanyModel(company_id=f"isin_{KR_RIGHT}", name="Right, Alpha Biologics"))
        s.flush()
        s.execute(text("UPDATE securities SET company_id = 'isin_' || isin WHERE security_id = 'right'"))
    assert _open(client) == ["right"]


def test_a_held_security_without_a_company_gets_a_suggestion_with_reasons(client, alpha):  # AC-50
    [row] = _get(client, "/unmatched")["rows"]
    assert (row["security_id"], row["isin"], row["held_in"]) == ("right", KR_RIGHT, [{"portfolio": "World Fund", "value_eur": 50}])
    assert row["suggestion"] == {
        "company_id": alpha, "name": "Alpha Biologics",
        "reasons": ["Same name in the holdings file", "Same country, KR", "Its share is held in the same portfolio"],
    }  # fmt: skip


def test_no_suggestion_when_two_companies_fit(db, client, alpha):  # noqa: F811
    with transaction(db) as s:
        _company(s, "Alpha Biologics Inc")
    assert _get(client, "/unmatched")["rows"][0]["suggestion"] is None


def test_a_match_moves_the_value_to_the_company_and_undo_takes_it_back(db, client, alpha):  # AC-51, AC-52  # noqa: F811
    def value():
        positions = client.get("/api/portfolio/positions", params={"portfolio_id": "p1"}).json()["positions"]
        return next(p["market_value_eur"] for p in positions if p["name"] == "Alpha Biologics")

    assert value() == 1000
    change = _post(client, "/match", security_id="right", company_id=alpha)
    assert (change["title"], change["by_name"]) == ("Matched Right, Alpha Biologics to Alpha Biologics", "Ana")
    assert _open(client) == [] and value() == 1050

    _undo(client, change)

    [row] = _get(client, "/unmatched")["rows"]
    assert row["suggestion"]["name"] == "Alpha Biologics" and value() == 1000


def test_undoing_a_match_clears_rows_a_later_file_brought(db, client, alpha):  # AC-109  # noqa: F811
    change = _post(client, "/match", security_id="right", company_id=alpha)
    with transaction(db) as s, recording(s, RELEASE, "Released", ANA, {}):
        _hold(s, "right", "", KR_RIGHT, alpha, as_of="2026-12-22")

    _undo(client, change)

    assert "right" in _open(client)
    with transaction(db) as s:
        assert set(s.scalars(text("SELECT company_id FROM holdings WHERE security_id = 'right'"))) == {None}


def test_one_match_is_undone_while_another_of_the_company_stays(db, client, alpha):  # noqa: F811
    with transaction(db) as s:
        _hold(s, "warrant", "Alpha Biologics Warrant")
    first = _post(client, "/match", security_id="right", company_id=alpha)
    _post(client, "/match", security_id="warrant", company_id=alpha)
    _undo(client, first)
    assert _open(client) == ["right"]


def test_set_aside_leaves_the_list_and_cash_is_never_in_it(db, client, alpha):  # AC-85  # noqa: F811
    with transaction(db) as s:
        _hold(s, "fund", "Money Market Fund", asset_class="fund")
        _hold(s, "_CURRENCYUSD", "US Dollar", asset_class="cash")
    change = _post(client, "/set-aside", security_ids=["fund"])
    assert change["title"] == "Set aside Money Market Fund"
    listed = _get(client, "/unmatched")
    assert [r["security_id"] for r in listed["rows"]] == ["right"]
    assert listed["cash"] == {"lines": 1, "currencies": ["USD"]}
    assert [r["security_id"] for r in listed["set_aside"]] == ["fund"]

    _undo(client, change)
    assert sorted(_open(client)) == ["fund", "right"]


def test_unknown_security_or_company_is_a_404(client, alpha):
    _post(client, "/match", 404, security_id="nope", company_id=alpha)
    _post(client, "/match", 404, security_id="right", company_id="00000000-0000-0000-0000-000000000001")
    _post(client, "/set-aside", 404, security_ids=["nope"])


# --- listed twice ---


def _groups(client):
    return {g["name"]: g for g in _get(client, "/twice")["groups"]}


def test_groups_of_one_name_with_advice(client, twins):  # AC-53
    groups = _groups(client)
    assert {name: g["advice"] for name, g in groups.items()} == {"Beta": "Keep apart", "Gamma": "Merge"}
    assert {e["name_apart"] for e in groups["Beta"]["entries"]} == {"Beta (Sweden)", "Beta (United States)"}


def test_a_sector_stored_as_unknown_tells_nothing_apart(db, client):  # noqa: F811
    with transaction(db) as s:
        _company(s, "Axia", SAP, "Brazil", "Utilities")
        _company(s, "Axia", SIEMENS, "Brazil", "Unclassified")
    group = _groups(client)["Axia"]
    assert group["advice"] == "Merge" and {e["sector"] for e in group["entries"]} == {"Utilities", None}


def test_the_entry_with_the_most_data_is_first(db, client, twins):  # noqa: F811
    with transaction(db) as s:
        _hold(s, "ms", "Gamma", MICROSOFT, twins["gamma_2"], 10)
    first = _groups(client)["Gamma"]["entries"][0]
    assert first["company_id"] == twins["gamma_2"] and first["held_in"] == [{"portfolio": "World Fund", "value_eur": 10}]


def test_without_holdings_the_entry_with_the_values_is_first(db, client, twins):  # noqa: F811
    last = _groups(client)["Gamma"]["entries"][-1]["company_id"]
    with transaction(db) as s:
        _fact(s, UUID(last), 1, m.Route.AUTO_ACCEPT)
    assert _groups(client)["Gamma"]["entries"][0]["company_id"] == last


def test_kept_apart_gets_names_and_is_not_asked_again(db, client, twins):  # AC-54  # noqa: F811
    before = _rows(db)
    change = _post(client, "/keep-apart", company_ids=[twins["beta_se"], twins["beta_us"]])
    assert set(_groups(client)) == {"Gamma"}
    assert [r["name"] for r in _get(client, "/companies", q="beta")["rows"]] == ["Beta (Sweden)", "Beta (United States)"]
    _undo(client, change)
    assert set(_groups(client)) == {"Beta", "Gamma"} and _rows(db) == before


def test_kept_apart_with_names_of_ones_own(client, twins):
    _post(client, "/keep-apart", company_ids=[twins["beta_se"], twins["beta_us"]], names={twins["beta_se"]: "Beta Bankers"})
    assert _get(client, f"/companies/{twins['beta_se']}")["name"] == "Beta Bankers"
    assert _get(client, f"/companies/{twins['beta_us']}")["name"] == "Beta (United States)"
    _post(client, "/keep-apart", 404, company_ids=[twins["beta_se"], "00000000-0000-0000-0000-000000000001"])


def test_kept_apart_twice_keeps_the_names(client, twins):
    pair = [twins["beta_se"], twins["beta_us"]]
    _post(client, "/keep-apart", company_ids=pair)
    assert _post(client, "/keep-apart", 409, company_ids=pair)["detail"] == "These companies are kept apart already."
    assert _get(client, f"/companies/{pair[0]}")["name"] == "Beta (Sweden)"


def test_follow_advice_leaves_out_what_was_decided_meanwhile(db, client, twins, monkeypatch):  # noqa: F811
    from arp.domains.data_hub.master import twice

    with transaction(db) as s:
        seen = twice.list_twice(s)
    twice.follow_advice(db, ANA)
    monkeypatch.setattr(twice, "list_twice", lambda _: seen)
    assert _post(client, "/twice/follow", 200) == {"merged": 0, "kept_apart": 0, "failed": []}


def test_what_shows_holdings_needs_the_right_to_see_them(client, alpha):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="bo", name="Bo", role="analyst", roles=[])
    _post(client, "/match", 403, security_id="right", company_id=alpha)
    _post(client, "/set-aside", 403, security_ids=["right"])
    _post(client, "/twice/follow", 403)
    new = {"name": "Delta", "identifiers": [{"scheme": "ISIN", "value": SAP}]}
    _post(client, "/companies", 403, **new, security_id="right")
    _post(client, "/companies", **new)


def test_a_merge_says_which_entry_went(client, twins):
    merged = client.post("/api/data-hub/companies/merge", json={"keep": twins["gamma"], "drop": twins["gamma_2"]}).json()
    assert (merged["title"], merged["detail"]) == ("Merged Gamma into Gamma", f"Merged entry: ISIN {MICROSOFT}")


def test_names_apart_fall_back_to_the_sector():
    from uuid import uuid4

    a, b, c = (m.Company(id=uuid4(), name="Eta", sector=sector) for sector in ("Energy", "Financials", None))
    assert list(names_apart([a, b, c]).values()) == ["Eta (Energy)", "Eta (Financials)", "Eta"]


def test_follow_advice_for_all_and_undo_each(db, client, twins):  # AC-104  # noqa: F811
    before = _rows(db)
    assert _post(client, "/twice/follow", 200) == {"merged": 1, "kept_apart": 1, "failed": []}
    assert _groups(client) == {}
    changes = client.get("/api/data-hub/changes").json()
    assert sorted(c["kind"] for c in changes) == ["keep_apart", "merge"]
    for change in changes:
        _undo(client, change)
    assert _rows(db) == before


def test_a_group_that_cannot_be_merged_stays_and_says_why(db, client, twins, monkeypatch):  # noqa: F811
    from arp.domains.data_hub.master import twice

    def refuse(*_):
        raise ValueError("Not these two.")

    monkeypatch.setattr(twice, "merge_companies", refuse)
    assert _post(client, "/twice/follow", 200) == {"merged": 0, "kept_apart": 1, "failed": [{"name": "Gamma", "reason": "Not these two."}]}
    assert set(_groups(client)) == {"Gamma"}


# --- all companies ---


def test_a_taken_or_wrong_identifier_is_refused(client, twins):  # AC-55
    path = f"/companies/{twins['gamma']}/identifiers"
    assert _post(client, path, 409, scheme="ISIN", value=APPLE)["detail"] == "This ISIN belongs to Beta."
    for scheme, value in (("ISIN", "US0378331006"), ("LEI", "ABC"), ("CIK", "12a"), ("TICKER", " ")):
        assert _post(client, path, 422, scheme=scheme, value=value)["detail"] == f"Not a valid {scheme}."


def test_an_added_isin_links_what_is_held_and_undo_unlinks_it(db, client, alpha):  # noqa: F811
    before = _rows(db)
    change = _post(client, f"/companies/{alpha}/identifiers", scheme="ISIN", value=KR_RIGHT.lower())
    assert _open(client) == []
    assert [h["security"] for h in _get(client, f"/companies/{alpha}")["held_in"]] == [KR_SHARE, KR_RIGHT]
    _undo(client, change)
    after = _rows(db)
    changed = {t for t in after if after[t] != before[t]}
    assert _open(client) == ["right"] and changed <= {"legacy_companies", "company_identifiers"}  # the older id stays


def _owners(db, isin):  # noqa: F811
    """The company on the security and on its holdings rows."""
    with transaction(db) as s:
        return {*s.scalars(text("SELECT company_uuid FROM securities WHERE isin = :i"), {"i": isin}),
                *s.scalars(text("SELECT h.company_id FROM holdings h JOIN securities s USING (security_id) WHERE s.isin = :i"), {"i": isin})}


def test_a_wrong_isin_corrected_lets_its_securities_go(db, client, alpha, twins):  # noqa: F811
    _post(client, f"/companies/{alpha}/identifiers", scheme="ISIN", value=KR_RIGHT)
    before = _rows(db)
    change = _correct(client, alpha, KR_RIGHT, value="US88160R1014", kind="typo")
    assert _open(client) == ["right"] and _owners(db, KR_RIGHT) == {None}
    _undo(client, change)
    assert _rows(db) == before


@pytest.mark.parametrize("kind", ["typo", "changed"])
def test_an_isin_given_to_its_real_owner_takes_the_holdings_along(db, client, alpha, twins, kind):  # noqa: F811
    _correct(client, alpha, KR_SHARE, value="US88160R1014", kind=kind)
    assert _owners(db, KR_SHARE) == ({None} if kind == "typo" else {UUID(alpha)})  # what ended still held it then
    before = _rows(db)
    change = _post(client, f"/companies/{twins['gamma']}/identifiers", scheme="ISIN", value=KR_SHARE)
    assert _owners(db, KR_SHARE) == {UUID(twins["gamma"])}
    assert [h["security"] for h in _get(client, f"/companies/{twins['gamma']}")["held_in"]] == [KR_SHARE]
    _undo(client, change)
    after = _rows(db)
    assert {t for t in after if after[t] != before[t]} <= {"legacy_companies", "company_identifiers"}  # the older id stays


def _meeting(s, meeting, isin, company, day):
    s.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, company_uuid, meeting_date) VALUES (:m, 't', :i, :c, :d)"),
              {"m": meeting, "i": isin, "c": company, "d": day})
    s.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, company_uuid) VALUES (:m, 't', :m, :c)"), {"m": meeting, "c": company})
    s.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote, company_uuid) VALUES (:m, 't', :m, 'for', :c)"), {"m": meeting, "c": company})


def _voted_at(db, meeting):  # noqa: F811
    """The company on the meeting, its item and its decision."""
    with transaction(db) as s:
        return {s.scalar(text(f"SELECT company_uuid FROM {table} WHERE {key} = :m"), {"m": meeting})
                for table, key in (("vote_meetings", "meeting_id"), ("vote_items", "item_id"), ("vote_decisions", "decision_id"))}


@pytest.mark.parametrize("kind", ["typo", "changed"])
def test_votes_follow_an_isin_but_not_from_before_it_changed(db, client, alpha, twins, kind):  # noqa: F811
    old, new = UUID(alpha), UUID(twins["gamma"])
    with transaction(db) as s:
        _meeting(s, "early", KR_SHARE, old, "2025-05-01")
        _meeting(s, "late", KR_SHARE, old, "2026-11-20")
        _meeting(s, "other", SAP, UUID(twins["beta_se"]), "2026-11-20")
    before = _rows(db)
    corrected = _correct(client, alpha, KR_SHARE, value="US88160R1014", kind=kind, **({"on": "2026-11-15"} if kind == "changed" else {}))
    assert _voted_at(db, "early") == _voted_at(db, "late") == {None if kind == "typo" else old}
    added = _post(client, f"/companies/{new}/identifiers", scheme="ISIN", value=KR_SHARE)
    assert (_voted_at(db, "early"), _voted_at(db, "late")) == ({new if kind == "typo" else old}, {new})
    assert _voted_at(db, "other") == {UUID(twins["beta_se"])}
    _undo(client, added)
    _undo(client, corrected)
    after = _rows(db)
    assert {t for t in after if after[t] != before[t]} <= {"legacy_companies", "company_identifiers"}  # the older id stays


def test_what_a_person_matched_stays_when_an_isin_moves(db, client, alpha, twins):  # noqa: F811
    _post(client, f"/companies/{alpha}/identifiers", scheme="ISIN", value=KR_RIGHT)
    _post(client, "/match", security_id="right", company_id=alpha)
    _correct(client, alpha, KR_RIGHT, value="US88160R1014", kind="typo")
    _post(client, f"/companies/{twins['gamma']}/identifiers", scheme="ISIN", value=KR_RIGHT)
    assert _owners(db, KR_RIGHT) == {UUID(alpha)}


def test_nothing_decides_whose_a_security_is_while_a_release_is_written(db, client, alpha, twins):  # noqa: F811
    match = _post(client, "/match", security_id="right", company_id=alpha)
    share = _isins(client, alpha)[KR_SHARE]["identifier_id"]
    isin, typo = {"scheme": "ISIN", "value": KR_RIGHT}, {"value": KR_RIGHT, "kind": "typo"}
    before = _rows(db)
    with transaction(db) as release:
        start_writing(release)
        refused = [
            _post(client, "/match", 409, security_id="share", company_id=alpha), _post(client, "/set-aside", 409, security_ids=["share"]),
            _post(client, "/twice/follow", 409), _post(client, "/companies", 409, name="Delta", identifiers=[isin]),
            _post(client, f"/companies/{alpha}/identifiers", 409, **isin),
            _post(client, f"/companies/{alpha}/identifiers/{share}/correct", 409, **typo), _undo(client, match, 409),
        ]
    assert {r["detail"] for r in refused} == {BEING_WRITTEN} and _rows(db) == before


def _isins(client, company):
    return {i["value"]: i for i in _get(client, f"/companies/{company}")["identifiers"]}


def _correct(client, company, current, status=201, **body):
    identifier = _isins(client, company)[current]["identifier_id"]
    return _post(client, f"/companies/{company}/identifiers/{identifier}/correct", status, **body)


def test_a_changed_identifier_ends_and_the_new_one_starts_that_day(client, twins):  # AC-56, AC-57
    change = _correct(client, twins["gamma"], SIEMENS, value=KR_SHARE, kind="changed", on="2026-11-15")
    isins = _isins(client, twins["gamma"])
    assert isins[SIEMENS]["valid_to"] == "2026-11-15"
    assert (isins[KR_SHARE]["valid_from"], isins[KR_SHARE]["valid_to"]) == ("2026-11-15", None)
    found = _get(client, "/companies", q=SIEMENS)  # also by the ended one
    assert (found["total"], [r["company_id"] for r in found["rows"]]) == (1, [twins["gamma"]])
    assert [c["change_id"] for c in _get(client, f"/companies/{twins['gamma']}/changes")["changes"]] == [change["change_id"]]
    _correct(client, twins["gamma"], SIEMENS, 422, value=KR_RIGHT, kind="typo")  # an ended one stays


def test_a_typo_is_replaced(client, twins):  # AC-103
    _correct(client, twins["gamma"], SIEMENS, value=KR_SHARE, kind="typo")
    [only] = _isins(client, twins["gamma"]).values()
    assert (only["value"], only["valid_to"]) == (KR_SHARE, None)


def test_a_change_cannot_lie_in_the_future(client, twins):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    _correct(client, twins["gamma"], SIEMENS, 422, value=KR_SHARE, kind="changed", on=tomorrow)
    _post(client, f"/companies/{twins['gamma']}/identifiers/999999/correct", 404, value=KR_SHARE, kind="typo")


def test_create_a_company(db, client, alpha):  # AC-102  # noqa: F811
    new = {"name": "Delta", "country": "Germany", "sector": "Energy", "identifiers": [{"scheme": "ISIN", "value": SAP}]}
    change = _post(client, "/companies", **new)
    assert (change["title"], change["kind"]) == ("Created Delta", "company")
    second = new | {"identifiers": [{"scheme": "ISIN", "value": SIEMENS}]}
    assert _post(client, "/companies", 409, **second)["detail"] == "Delta already exists."
    _post(client, "/companies", **second, even_so=True)
    assert _get(client, "/companies", q="delta")["total"] == 2
    for incomplete in (new | {"name": " "}, new | {"identifiers": []}):
        assert _post(client, "/companies", 422, **incomplete)["detail"] == "Give a name and at least one identifier."
    _undo(client, change)
    assert _get(client, "/companies", q="delta")["total"] == 1


@pytest.mark.parametrize("isin", [SAP, KR_RIGHT])  # another security's, and that of the security itself
def test_create_a_company_for_a_security_is_two_changes(db, client, alpha, isin):  # noqa: F811
    before = _rows(db)
    created = _post(client, "/companies", name="Epsilon", identifiers=[{"scheme": "ISIN", "value": isin}], security_id="right")
    assert _open(client) == []
    [in_the_way] = _undo(client, created, 409)["detail"]["blocked_by"]
    assert in_the_way["kind"] == "match"
    _undo(client, in_the_way)
    _undo(client, created)
    assert _open(client) == ["right"] and _rows(db) == before


def test_all_companies_filters_pages_and_exports(db, client, twins):  # noqa: F811
    with transaction(db) as s:
        _company(s, "=Sum", country="SE")
    page = _get(client, "/companies", limit=2)
    assert (page["total"], len(page["rows"])) == (5, 2)
    assert page["countries"] == ["Germany", "Sweden", "United States"] and page["sectors"] == ["Energy", "Financials"]
    assert _get(client, "/companies", country="Sweden")["total"] == 2  # stored as `SE` and as `Sweden`
    assert [r["company_id"] for r in _get(client, "/companies", sector="Energy")["rows"]] == [twins["beta_us"]]
    csv = client.get(f"{MASTER}/companies.csv", params={"country": "Sweden"})
    assert csv.headers["content-type"].startswith("text/csv")
    header, *lines = csv.text.splitlines()
    assert header == "name,country,sector,isin,lei,cik,ticker"
    assert sorted(lines) == ["'=Sum,Sweden,,,,,", f"Beta,Sweden,Financials,{SAP},,,"]  # where `=` sorts depends on the database


def test_a_merged_company_opens_the_one_it_went_into(client, twins):
    client.post("/api/data-hub/companies/merge", json={"keep": twins["gamma"], "drop": twins["gamma_2"]})
    assert _get(client, f"/companies/{twins['gamma_2']}")["company_id"] == twins["gamma"]
    assert client.get(f"{MASTER}/companies/00000000-0000-0000-0000-000000000001").status_code == 404


# --- who may do what, and what a change says ---


def test_holdings_and_writes_need_their_role(client, alpha):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="Vic", role="viewer")
    assert client.get(f"{MASTER}/unmatched").status_code == client.get(f"{MASTER}/twice").status_code == 403
    assert _get(client, f"/companies/{alpha}")["held_in"] is None
    _post(client, "/match", 403, security_id="right", company_id=alpha)
    _post(client, "/twice/follow", 403)


def test_a_release_with_a_master_file_says_what_it_changed(db, client):  # noqa: F811
    with transaction(db) as s, recording(s, RELEASE, "Released", ANA, {"master": {"new": 3, "changed": 2, "gone": 1}}):
        pass
    [change] = client.get("/api/data-hub/changes").json()
    assert change["detail"] == "Security Master: 3 new, 2 changed, 1 gone"


# --- a new state ---


@pytest.fixture
def hub(db):  # noqa: F811
    with data_hub(db) as hub:
        yield hub


@pytest.fixture
def right_in_new_state(hub):
    """A right on Siemens in a new state, matched to Siemens: the security's id, the company and the match."""
    hub.load(holdings_file(P1=[(HUB_SIEMENS, "Siemens", 50), (KR_RIGHT, "Siemens Rights", 50)], P2=[(HUB_SIEMENS, "Siemens", 100)]))
    [row] = _get(hub.client, "/unmatched")["rows"]
    return row["security_id"], hub.siemens, _post(hub.client, "/match", security_id=row["security_id"], company_id=hub.siemens)


def test_a_match_counts_for_a_new_state_at_once_and_undo_opens_the_point_again(hub, right_in_new_state):
    security, siemens, match = right_in_new_state
    assert _open(hub.client) == [] and hub.point("unmatched") is None
    held = _get(hub.client, f"/companies/{siemens}")["held_in"]
    assert {h["security"] for h in held} == {HUB_SIEMENS}  # what everyone sees now, not the new file
    _undo(hub.client, match)
    assert _open(hub.client) == [security] and hub.point("unmatched") is not None


def test_a_match_undone_in_a_waiting_state_stops_the_release(hub, right_in_new_state):  # AC-92
    state = hub.new_id()
    hub.step(state, "send")
    _undo(hub.client, right_in_new_state[2])
    hub.act_as(APPROVER)
    refused = hub.post(f"/states/{state}/release")
    assert (refused.status_code, refused.json()["detail"]) == (409, "1 points stop the release.")
    assert hub.get(f"/states/{state}")["status"] == "waiting"


def test_undoing_a_match_a_release_used_takes_the_company_off_every_row(hub, right_in_new_state):  # AC-109
    security, _, match = right_in_new_state
    hub.release()
    assert _open(hub.client) == []
    _undo(hub.client, match)
    assert _open(hub.client) == [security]
    rows = hub.in_use()
    assert {r[-1] for r in rows["holdings"] if r[3] == security} == {None}
    assert [r[1:3] for r in rows["securities"] if r[0] == security] == [(None, None)]
    assert [r[1:3] for r in rows["resolutions"] if r[0] == security and (r[1] or r[2])] == []
