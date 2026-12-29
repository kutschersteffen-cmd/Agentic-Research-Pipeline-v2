"""Company graph (spec company-graph): subsidiaries, directors and officers. Every name here is invented."""

import asyncio
from datetime import date
from zipfile import ZipFile

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.domains.data_hub.company_graph import from_annual_report, from_gleif, read_insider_zip, store_entities
from arp.domains.data_hub.company_graph.subsidiaries import NoList, Subsidiary, SubsidiaryList
from arp.domains.data_hub.company_graph.subsidiary_exhibit import read_subsidiary_list
from arp.ingestion.edgar import EdgarDocumentSource
from arp.platform import sec_client

SECRETS = ("12 Hidden Lane", "Hideville", "ZZ-REMARK")  # what the data set holds and ARP must never store


@pytest.fixture
def companies(pg):
    """Alpha (CIK 1) and Beta (CIK 2)."""
    with transaction(pg) as s:
        return {name: resolve(s, [(m.IdScheme.CIK, cik), (m.IdScheme.ISIN, isin)], name=name, allow_create=True).company_id
                for name, cik, isin in (("Alpha Metals Inc", "1", "US0000000001"), ("Beta Power Corp", "2", "US0000000002"))}


def _zip(path, filings):
    """SEC's quarterly data set. Each filing: (accession, filed, period, left, issuer, [(number, name, relationship, title)])."""
    submissions = ["ACCESSION_NUMBER\tFILING_DATE\tPERIOD_OF_REPORT\tNOT_SUBJECT_SEC16\tISSUERCIK\tISSUERNAME\tREMARKS"]
    owners = ["ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNERNAME\tRPTOWNER_RELATIONSHIP\tRPTOWNER_TITLE\tRPTOWNER_STREET1\tRPTOWNER_CITY"]
    for accession, filed, period, left, issuer, people in filings:
        submissions.append("\t".join((accession, filed, period, left, issuer, "Some issuer", SECRETS[2])))
        owners += ["\t".join((accession, *person, *SECRETS[:2])) for person in people]
    with ZipFile(path, "w") as z:
        z.writestr("SUBMISSION.tsv", "\n".join(submissions))
        z.writestr("REPORTINGOWNER.tsv", "\n".join(owners))
        z.writestr("NONDERIV_TRANS.tsv", "ACCESSION_NUMBER\tTRANS_SHARES\n" + SECRETS[2])
    return path


def _load(path):
    result = CliRunner().invoke(db_app, ["graph", "load-insiders", str(path)])
    assert result.exit_code == 0, result.output
    return result.output


def _graph(company_id, **more):
    from arp.api.main import app

    with TestClient(app) as client:
        answer = client.post("/api/semantic/query/company-graph", json={"company_ids": [str(company_id)], **more})
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.mark.parametrize(("html", "expected"), [
    ("<table><tr><td>Name of Subsidiary</td><td>Jurisdiction of Incorporation</td></tr>"
     "<tr><td>Alpha Ore LLC (1)</td><td>\u200b</td><td>Delaware</td></tr><tr><td>Alpha Erz GmbH</td><td>Germany</td><td>100%</td></tr></table>",
     [("Alpha Ore LLC", "Delaware"), ("Alpha Erz GmbH", "Germany")]),
    ("<table><tr><td>1</td><td>Alpha Ore LLC</td><td>Delaware</td></tr></table>", [("Alpha Ore LLC", "Delaware")]),
    ("<table><tr><td><p>Alpha Ore LLC</p><p>Alpha Erz GmbH</p></td><td><p>Delaware</p><p>Germany</p></td></tr></table>",
     [("Alpha Ore LLC", "Delaware"), ("Alpha Erz GmbH", "Germany")]),
    ("<table><tr><td>Alpha Ore LLC (Ohio)</td></tr></table>", [("Alpha Ore LLC", "Ohio")]),
    ("<div>Alpha Ore LLC\xa0\xa0\xa0\xa0Delaware</div><div>Alpha Erz GmbH – a German limited liability company</div>"
     "<div>Alpha Homes, LLC, Oklahoma</div><div>Alpha Realty, LLC (DE)</div>",
     [("Alpha Ore LLC", "Delaware"), ("Alpha Erz GmbH", "German"), ("Alpha Homes, LLC", "Oklahoma"), ("Alpha Realty, LLC", "DE")]),
    ("<table><tr><td>Alpha Ore LLC</td><td>Delaware</td></tr></table>"
     "<table><tr><td>Alpha Ore LLC</td><td>Old Ore Company, Inc.</td></tr></table>", [("Alpha Ore LLC", "Delaware")]),
    ("<p>The company has no significant subsidiaries.</p>", []),
])  # fmt: skip
def test_the_subsidiary_list_of_an_annual_report(html, expected):  # AC-1
    assert read_subsidiary_list(html.encode()) == expected


class _Sec:
    """Answers for SEC: one 10-K whose filing has Exhibit 21, or none."""

    def __init__(self, exhibit: str | None):
        self.exhibit = exhibit

    async def get(self, url):
        request = httpx.Request("GET", url)
        if "submissions" in url:
            columns = {"form": ["8-K", "10-K"], "accessionNumber": ["1-26-2", "1-26-1"], "primaryDocument": ["b.htm", "a.htm"],
                       "filingDate": ["2026-03-01", "2026-02-20"], "reportDate": ["", "2025-12-31"]}
            return httpx.Response(200, json={"filings": {"recent": columns}}, request=request)
        if url.endswith("/1-26-1-index.htm"):
            kinds = [("10-K", "a.htm"), ("EX-211", "no.htm")] + ([("EX-21.1", "ex21.htm")] if self.exhibit is not None else [])
            rows = "".join(f'<tr><td>1</td><td>x</td><td><a href="/Archives/edgar/data/1/1261/{doc}">{doc}</a></td><td>{kind}</td></tr>'
                           for kind, doc in kinds)
            return httpx.Response(200, text=f"<table>{rows}</table>", request=request)
        assert url == "https://www.sec.gov/Archives/edgar/data/1/1261/ex21.htm"
        return httpx.Response(200, text=self.exhibit, request=request)

    async def wait(self, seconds):
        pass


def _annual_report(tmp_path, exhibit):
    sec_client.use_stand_in(_Sec(exhibit))
    try:
        return asyncio.run(from_annual_report(EdgarDocumentSource("test", tmp_path), "1"))
    finally:
        sec_client.use_stand_in(None)


def test_exhibit_21_of_the_newest_10k(tmp_path):  # AC-1
    found = _annual_report(tmp_path, "<table><tr><td>Alpha Ore LLC</td><td>Delaware</td></tr></table>")
    assert found == SubsidiaryList("sec_filing", "https://www.sec.gov/Archives/edgar/data/1/1261/ex21.htm", date(2025, 12, 31),
                                   [Subsidiary("Alpha Ore LLC", "Delaware")])


@pytest.mark.parametrize(("exhibit", "reason"), [(None, "no EX-21"), ("<p>None.</p>", "could not be read")])
def test_a_missing_or_unknown_list_is_said(tmp_path, exhibit, reason):  # AC-2
    with pytest.raises(NoList, match=reason):
        _annual_report(tmp_path, exhibit)


def test_gleif_children_of_all_pages():  # AC-3
    def record(lei, name, status="ACTIVE"):
        return {"id": lei, "attributes": {"entity": {"legalName": {"name": name}, "legalAddress": {"country": "DE"}, "status": status}}}

    def answer(request):
        if request.url.path.endswith("direct-children"):
            return httpx.Response(404)
        page = request.url.params["page[number]"]
        data = [record("L1", "Alpha Erz GmbH")] if page == "1" else [record("L2", "Alpha Kupfer GmbH"), record("L3", "Gone GmbH", "INACTIVE")]
        return httpx.Response(200, json={"data": data, "meta": {"pagination": {"lastPage": 2}}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            return await from_gleif(client, "TOP", date(2026, 12, 27))

    assert asyncio.run(run()).entities == [Subsidiary("Alpha Erz GmbH", "DE", "L1"), Subsidiary("Alpha Kupfer GmbH", "DE", "L2")]


def test_a_new_list_replaces_the_old_one_and_both_sources_merge(companies, pg):  # AC-4, AC-4a
    alpha = companies["Alpha Metals Inc"]
    with transaction(pg) as s:
        for source, day, names in (
            ("sec_filing", date(2025, 12, 31), ["Alpha Metals, Inc.", "Alpha Ore LLC", "Alpha Zinc LLC"]),
            ("sec_filing", date(2024, 12, 31), ["Alpha Ore LLC", "Alpha Sold LLC"]),
            ("gleif", date(2026, 12, 27), ["ALPHA ORE, LLC", "Alpha Erz GmbH"]),
        ):
            store_entities(s, alpha, SubsidiaryList(source, f"{source} {day}", day, [Subsidiary(n, "DE") for n in names]))
        ore = s.query(m.GroupEntity).filter_by(name="Alpha Ore LLC").one()
        assert (ore.first_on, ore.last_on, ore.source_doc) == (date(2024, 12, 31), date(2025, 12, 31), "sec_filing 2025-12-31")
    found = _graph(alpha, entity_limit=2)["companies"][0]
    assert [e["name"] for e in found["subsidiaries"]] == ["Alpha Erz GmbH", "Alpha Ore LLC"]
    assert (found["subsidiary_count"], found["subsidiaries_by_country"]) == (3, {"DE": 3})


def _two_quarters(tmp_path):
    early = _zip(tmp_path / "q1.zip", [
        ("0-26-1", "02-FEB-2026", "30-JAN-2026", "0", "1", [("11", "Muster Erika", "Director", "")]),
        ("0-26-2", "03-FEB-2026", "02-FEB-2026", "", "2", [("11", "Muster Erika", "Director,TenPercentOwner", "")]),
        ("0-26-3", "03-FEB-2026", "02-FEB-2026", "", "0000000001", [("12", "Beispiel Max", "Director,Officer", "Chief Financial Officer")]),
        ("0-26-4", "03-FEB-2026", "02-FEB-2026", "", "1", [("13", "Muster Erika", "Officer", "See Remarks")]),
        ("0-26-5", "03-FEB-2026", "02-FEB-2026", "", "1", [("14", "Sample Growth Fund II, L.P.", "Director", ""),
                                                           ("15", "Owner Otto", "TenPercentOwner", "")]),
        ("0-26-6", "03-FEB-2026", "02-FEB-2026", "", "99", [("16", "Other Olga", "Director", "")]),
    ])
    late = _zip(tmp_path / "q2.zip", [
        ("0-26-7", "04-MAY-2026", "01-MAY-2026", "", "1", [("12", "Beispiel Max", "Officer", "President and CEO")]),
        ("0-26-8", "04-MAY-2026", "01-MAY-2026", "true", "2", [("11", "Muster Erika", "Director", "")]),
    ])
    return early, late


@pytest.mark.parametrize("order", [(0, 1), (1, 0), (0, 1, 0, 1)])
def test_directors_and_officers_whatever_the_load_order(companies, tmp_path, order):  # AC-5, AC-6
    files = _two_quarters(tmp_path)
    for i in order:
        _load(files[i])
    people = _graph(companies["Alpha Metals Inc"])["companies"][0]["people"]
    assert [(p["sec_number"], p["name"], [(r["role"], r["title"], r["last_on"]) for r in p["roles"]]) for p in people] == [
        ("0000000012", "Beispiel Max", [("officer", "President and CEO", "2026-05-01")]),
        ("0000000011", "Muster Erika", [("director", "", "2026-01-30")]),
        ("0000000013", "Muster Erika", [("officer", "", "2026-02-02")]),  # same name, other SEC number: another person
    ]
    assert all(p["elsewhere"] == [] for p in people)  # she left Beta in May
    former = _graph(companies["Alpha Metals Inc"], include_former=True)["companies"][0]["people"]
    assert [(r["company"], r["left_on"]) for p in former for r in p["elsewhere"]] == [("Beta Power Corp", "2026-05-01")]
    assert {r["title"] for p in former for r in p["roles"] if r["role"] == "officer"} == {"President and CEO", "Chief Financial Officer", ""}


def test_who_is_left_out_as_a_firm_is_printed(companies, tmp_path):  # AC-12
    out = _load(_two_quarters(tmp_path)[0])
    assert "left out as funds or firms (1): Sample Growth Fund II, L.P." in out
    CliRunner().invoke(db_app, ["graph", "forget-person", "14"])
    assert "left out" not in _load(_two_quarters(tmp_path)[0])  # a person whose name looks like a firm can be forgotten too


def test_a_shared_director_and_one_silent_for_a_year(companies, tmp_path):  # AC-6, AC-7
    _load(_zip(tmp_path / "q.zip", [
        ("0-26-1", "02-FEB-2026", "30-JAN-2026", "0", "1", [("11", "Muster Erika", "Director", "")]),
        ("0-26-2", "03-FEB-2026", "02-FEB-2026", "", "2", [("11", "Muster Erika", "Director", "")]),
        ("0-24-3", "03-FEB-2024", "02-FEB-2024", "", "1", [("12", "Beispiel Max", "Director", "")]),
    ]))
    answer = _graph(companies["Alpha Metals Inc"])
    [erika] = answer["companies"][0]["people"]
    assert [(r["company"], r["source_doc"]) for r in erika["elsewhere"]] == [
        ("Beta Power Corp", "https://www.sec.gov/Archives/edgar/data/2/0262/0-26-2-index.htm")]
    assert any("not an empty board" in c for c in answer["caveats"])


def test_nothing_but_name_number_role_and_source_is_stored(companies, pg, tmp_path):  # AC-8
    path = _two_quarters(tmp_path)[0]
    _load(path)
    with transaction(pg) as s:
        assert set(s.scalars(text("SELECT column_name FROM information_schema.columns WHERE table_name IN ('people', 'person_roles')"))) == {
            "sec_number", "name", "id", "company_id", "role", "title", "first_on", "last_on", "left_on", "source_doc"}
        stored = " ".join(str(row) for t in ("people", "person_roles") for row in s.execute(text(f"SELECT * FROM {t}")))
    assert "Muster Erika" in stored
    assert not [secret for secret in SECRETS if secret in stored]
    assert not [f for f in read_insider_zip(path, {"0000000001"}).people if any(secret in str(f) for secret in SECRETS)]


def test_a_deleted_person_stays_away(companies, pg, tmp_path):  # AC-9
    from uuid import uuid4

    files = _two_quarters(tmp_path)
    _load(files[0])
    with transaction(pg) as s:  # what a merge of two companies keeps for its undo
        change = uuid4()
        s.execute(text("INSERT INTO data_changes (change_id, kind, title, by_id, by_name) VALUES (:c, 'merge', 't', 'u', 'u')"), {"c": change})
        s.execute(text("SELECT set_config('arp.change_id', :c, true)"), {"c": str(change)})
        s.execute(text("UPDATE person_roles SET title = title"))
        assert s.scalar(text("SELECT count(*) FROM change_journal")) == 5
    result = CliRunner().invoke(db_app, ["graph", "forget-person", "11"])
    assert result.stdout.startswith("deleted and blocked\n") and "audit trails" in result.stdout
    _load(files[1])
    _load(files[0])
    with transaction(pg) as s:
        for table in ("people", "person_roles"):
            assert s.scalar(text(f"SELECT count(*) FROM {table} WHERE sec_number = '0000000011'")) == 0
        assert s.scalar(text("SELECT count(*) FROM change_journal WHERE table_name = 'person_roles' AND old_row->>'sec_number' = '0000000011'")) == 0
    assert "blocked for later loads" in CliRunner().invoke(db_app, ["graph", "forget-person", "77"]).stdout


def test_merging_two_companies_joins_their_boards(companies, pg, tmp_path):  # AC-10
    from arp.db.companies import merge

    _load(_two_quarters(tmp_path)[0])
    with transaction(pg) as s:
        merge(s, companies["Alpha Metals Inc"], companies["Beta Power Corp"])
    people = _graph(companies["Beta Power Corp"])["companies"][0]["people"]  # the old id opens the company it went into
    assert [p["sec_number"] for p in people] == ["0000000012", "0000000011", "0000000013"]
    assert all(p["elsewhere"] == [] for p in people)


def test_an_unknown_company_is_named(companies):  # AC-7
    answer = _graph("CIK:424242")
    assert (answer["companies"], answer["unknown"]) == ([], ["CIK:424242"])
