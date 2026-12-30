"""Slice 1 of spec national-filing-registers: the French register in Argus step 2 (AC-1..25, AC-90, AC-91)."""

import json
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli import app as cli_app
from arp.config import get_settings
from arp.discovery.registers.france import list_url
from tests.job_helpers import run_queued
from tests.pdf_fixtures import FILLER, make_pdf

ISIN = "FR0000120073"
OTHER = "FR0000120271"
PACKAGE = Path(__file__).parent / "fixtures" / "esef" / "beispiel-2024.zip"
RD, AFAR = "Registration document", "Annual financial and audit reports"
FILE = "https://files.example.test/{}"


def day(ago: int) -> str:
    return (date.today() - timedelta(days=ago)).isoformat() + "T08:00:00+00:00"


def row(ago: int, title: str, name: str, kind: str = RD) -> dict:
    return {"uin_dat_amf": day(ago), "informationdeposee_inf_tit_inf": title, "subtype_of_information": kind,
            "url_de_recuperation": FILE.format(name)}


def lines(folder: Path) -> list[dict]:
    path = folder / "calls.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


class Registers:
    """A stand-in `registers.json` and the calls made against it."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.answers = folder, {}

    def lists(self, isin: str, *rows: dict, status: int = 200) -> None:
        self.answers[list_url(isin)] = {"status": status, "body": {"total_count": len(rows), "results": list(rows)}}

    def file(self, name: str, source: Path | bytes | None = None, status: int = 200, content_type: str = "application/zip") -> None:
        entry: dict = {"status": status, "headers": {"content-type": content_type}}
        if source is not None:
            data = source if isinstance(source, bytes) else source.read_bytes()
            (self.folder / name).write_bytes(data)
            entry["file"] = name
        self.answers[FILE.format(name)] = entry

    def save(self) -> None:
        (self.folder / "registers.json").write_text(json.dumps(self.answers))

    def calls(self, kind: str = "register") -> list[dict]:
        return [c for c in lines(self.folder) if c["kind"] == kind]


@pytest.fixture
def reg(pg, tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    folder.mkdir()
    for name, value in {"STANDINS_DIR": folder, "DOCUMENTS_DIR": tmp_path / "docs", "RUNS_DIR": tmp_path / "runs",
                        "DISCOVERY_STATE_DIR": tmp_path / "state", "CACHE_DIR": tmp_path / "cache", "ESEF_ENABLED": "false",
                        "DOCUMENT_STORE_DIR": tmp_path / "store"}.items():
        monkeypatch.setenv(f"ARP_{name}", str(value))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ARP_FILING_REGISTERS", raising=False)
    get_settings.cache_clear()
    yield Registers(folder)
    get_settings.cache_clear()


@pytest.fixture
def client(reg):
    return TestClient(app)


def flow(client, companies: str, year: int = 2024, source: str = "filings") -> str:
    fid = client.post("/api/argus/flows").json()["flow_id"]
    assert client.post(f"/api/argus/flows/{fid}/companies/upload",
                       files={"file": ("u.csv", "name,company_id,isin\n" + companies)}).status_code == 200
    assert client.patch(f"/api/argus/flows/{fid}", json={"reporting_year": year, "source": source}).status_code == 200
    return fid


def search(client, pg, fid: str, company_id: str | None = None) -> dict:
    r = client.post(f"/api/argus/flows/{fid}/documents/find", json={"company_id": company_id} if company_id else None)
    assert r.status_code == 200, r.text
    run_queued(pg)
    return client.get(f"/api/argus/flows/{fid}").json()


def notes(view: dict, company_id: str = "AIR") -> list[dict]:
    return [n for n in view["register_notes"] if n["company_id"] == company_id]


AIR = f"Air Liquide,air,{ISIN}\n"


def test_a_package_is_loaded_as_an_official_filing(client, reg, pg):  # AC-1, AC-2, AC-16
    reg.lists(ISIN, row(40, "Document d'enregistrement universel 2024", "air.xbri"))
    reg.file("air.xbri", PACKAGE, content_type="application/octet-stream")
    reg.save()
    view = search(client, pg, flow(client, AIR))
    [file] = view["files"]
    assert file["filename"].endswith(".zip") and file["doc_type"] == "10-K" and file["source"] == "filings"
    assert (file["check"], file["passes"]) == ("✓ Air Liquide, 2024", True)
    [note] = notes(view)
    filed = (date.today() - timedelta(days=40)).isoformat()
    assert (note["state"], note["message"]) == ("loaded", f"French register (AMF): annual report filed {filed}.")


def test_the_late_annual_financial_report_wins_after_180_days(client, reg, pg):  # AC-3, AC-4
    for gap, expected in ((190, "afar.zip"), (50, "rd.zip")):
        reg.answers.clear()
        reg.lists(ISIN, row(200 - (190 - gap), "Document d'enregistrement universel", "rd.zip"),
                  row(10, "Rapport financier annuel", "afar.zip", AFAR))
        reg.file("rd.zip", PACKAGE)
        reg.file("afar.zip", PACKAGE)
        reg.save()
        before = len(reg.calls())
        fid = flow(client, f"Air Liquide,air{gap},{ISIN}\n")
        search(client, pg, fid)
        asked = [c["url"] for c in reg.calls()[before:]]
        assert FILE.format(expected) in asked and len(asked) == 2


def test_a_results_press_release_is_not_an_annual_report(client, reg, pg):  # AC-5
    reg.lists(ISIN, row(5, "Full-year 2025 results", "results.zip", AFAR), row(30, "Rapport financier annuel 2025", "annual.zip", AFAR))
    reg.file("annual.zip", PACKAGE)
    reg.save()
    search(client, pg, flow(client, AIR))
    assert [c["url"] for c in reg.calls()] == [list_url(ISIN), FILE.format("annual.zip")]


def test_nothing_current_is_none(client, reg, pg):  # AC-6, AC-7
    reg.lists(ISIN, row(10, "Mise à disposition du document d'enregistrement universel", "x.pdf"), row(600, "Document", "old.zip"))
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert view["files"] == []
    assert [n["message"] for n in notes(view)] == ["French register (AMF): no annual report filed in the last 18 months."]
    assert reg.calls()[1:] == []


def test_a_package_without_a_report_is_dropped_for_the_next_one(client, reg, pg, tmp_path):  # AC-8
    reg.lists(ISIN, row(10, "Rapport 2024", "empty.zip", AFAR), row(60, "Document 2024", "good.zip"))
    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("p/META-INF/reportPackage.xml", "<x/>")
    reg.file("empty.zip", empty)
    reg.file("good.zip", PACKAGE)
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert len(view["files"]) == 1 and view["files"][0]["passes"]
    assert not list((Path(get_settings().documents_dir) / "AIR" / "10-K").glob("empty*"))


def test_a_register_that_does_not_answer_is_a_note(client, reg, pg):  # AC-9
    reg.answers[list_url(ISIN)] = {"status": 503}
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert [n["message"] for n in notes(view)] == ["French register (AMF) did not answer (503)."]
    assert [w["seconds"] for w in reg.calls("register_wait")] == [5, 10, 20]
    assert len(reg.calls()) == 4


def test_a_403_ends_the_requests_of_the_run(client, reg, pg):  # AC-10
    reg.answers[list_url(ISIN)] = {"status": 403}
    reg.answers[list_url(OTHER)] = {"status": 403}
    reg.save()
    view = search(client, pg, flow(client, AIR + f"Other,oth,{OTHER}\n"))
    assert len(reg.calls()) == 1
    assert [n["message"] for n in view["register_notes"]] == ["French register (AMF) did not answer (403)."] * 2


def test_the_isin_of_the_company_register_is_used(client, reg, pg):  # AC-11
    reg.lists(ISIN, row(40, "Document 2024", "air.zip"))
    reg.file("air.zip", PACKAGE)
    reg.save()
    fid = client.post("/api/argus/flows").json()["flow_id"]
    client.post(f"/api/argus/flows/{fid}/companies/upload",
                files={"file": ("u.csv", f"name,isin,lei\nAir Liquide,{ISIN},969500MMPQVHK671GT54\n")})
    other = client.post("/api/argus/flows").json()["flow_id"]  # the same company by its LEI only
    client.post(f"/api/argus/flows/{other}/companies/upload", files={"file": ("u.csv", "name,lei\nAir Liquide,969500MMPQVHK671GT54\n")})
    client.patch(f"/api/argus/flows/{other}", json={"source": "filings", "reporting_year": 2024})
    search(client, pg, other)
    assert list_url(ISIN) in [c["url"] for c in reg.calls()]


def test_other_countries_and_no_isin_ask_no_register(client, reg, pg):  # AC-12, AC-13, AC-90
    reg.save()
    csv = "Apple,aapl,US0378331005\nPhilips,phi,NL0000009538\nNo isin,noi,\n"
    view = search(client, pg, flow(client, csv))
    assert reg.calls() == [] and view["register_notes"] == []


def test_the_switch_turns_the_step_off(client, reg, pg, monkeypatch):  # AC-13
    monkeypatch.setenv("ARP_FILING_REGISTERS", "")
    get_settings.cache_clear()
    reg.lists(ISIN, row(40, "Document 2024", "air.zip"))
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert reg.calls() == [] and view["register_notes"] == []


def test_the_annual_report_loaded_from_the_register_skips_its_web_search(client, reg, pg):  # AC-14
    reg.lists(ISIN, row(40, "Document 2024", "air.zip"))
    reg.file("air.zip", PACKAGE)
    reg.save()
    (reg.folder / "search.json").write_text(json.dumps({"results": []}))
    search(client, pg, flow(client, AIR, source="filings_web"))
    queries = [c["query"] for c in lines(reg.folder) if c["kind"] == "search"]
    assert queries and not any("annual report" in q.lower() for q in queries)


def test_three_companies_wait_one_second_between_requests(client, reg, pg):  # AC-15
    isins = ["FR0000120073", "FR0000120271", "FR0000121014"]
    for i in isins:
        reg.lists(i, row(10, "Mise à disposition", "x.pdf"))
    reg.save()
    search(client, pg, flow(client, "".join(f"C{i},c{i},{n}\n" for i, n in enumerate(isins))))
    assert len(reg.calls()) == 3 and [w["seconds"] for w in reg.calls("register_wait")] == [1.0, 1.0]


def test_a_year_that_is_not_the_expected_one_fails_the_check(client, reg, pg):
    reg.lists(ISIN, row(40, "Document 2024", "air.zip"))
    reg.file("air.zip", PACKAGE)
    reg.save()
    view = search(client, pg, flow(client, AIR, year=2025))
    assert (view["files"][0]["check"], view["files"][0]["passes"]) == ("Year 2024, expected 2025", False)


def test_a_damaged_or_encrypted_package_is_dropped_for_the_next_one(client, reg, pg, tmp_path):  # AC-8
    reg.lists(ISIN, row(10, "Rapport 2024", "damaged.zip"), row(20, "Rapport 2024", "locked.zip"),
              row(60, "Document 2024", "good.zip"))
    good = PACKAGE.read_bytes()
    with zipfile.ZipFile(PACKAGE) as z:
        report = z.infolist()[-1]  # the member that holds the report
    stream = report.header_offset + 30 + len(report.filename.encode())
    damaged = bytearray(good)
    damaged[stream + 200:stream + 260] = b"\x00" * 60  # zlib.error when read
    reg.file("damaged.zip", bytes(damaged))
    locked = bytearray(good)
    for signature, flag_at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # the "encrypted" flag: RuntimeError when read
        at = good.find(signature)
        while at >= 0:
            locked[at + flag_at] |= 1
            at = good.find(signature, at + 4)
    reg.file("locked.zip", bytes(locked))
    reg.file("good.zip", PACKAGE)
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert [f["filename"] for f in view["files"]] == [view["files"][0]["filename"]] and view["files"][0]["passes"]
    assert [n["state"] for n in notes(view)] == ["loaded"]
    assert len(list((Path(get_settings().documents_dir) / "AIR" / "10-K").iterdir())) == 1


def test_a_web_page_is_not_an_annual_report(client, reg, pg):  # AC-8, AC-23, AC-25
    reg.lists(ISIN, row(10, "Rapport financier annuel 2025", "down.pdf", AFAR), row(20, "Document 2024", "cover.xhtml"))
    reg.file("down.pdf", b"<html>Service temporarily unavailable</html>", content_type="text/html")
    reg.file("cover.xhtml", b"<html xmlns='http://www.w3.org/1999/xhtml'><body>cover page</body></html>", content_type="application/xhtml+xml")
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert view["files"] == []
    [note] = notes(view)
    assert note["state"] == "listed" and "no report in the file" in note["message"]
    assert not list((Path(get_settings().documents_dir) / "AIR" / "10-K").glob("*"))


def test_a_broken_package_does_not_delete_the_good_one_with_the_same_title(client, reg, pg):  # AC-8
    reg.lists(ISIN, row(60, "Rapport financier annuel", "old.zip", AFAR))
    reg.file("old.zip", PACKAGE)
    reg.save()
    fid = flow(client, AIR)
    [first] = search(client, pg, fid)["files"]
    reg.lists(ISIN, row(10, "Rapport financier annuel", "new.zip", AFAR), row(60, "Rapport financier annuel", "old.zip", AFAR))
    reg.file("new.zip", b"not a zip")
    reg.file("old.zip", status=503)
    reg.save()
    view = search(client, pg, fid)
    assert [f["filename"] for f in view["files"]] == [first["filename"]]


def test_four_companies_stop_asking_a_register_that_gave_up_twice(client, reg, pg):  # AC-26
    isins = ("FR0000120073", "FR0000120271", "FR0000121014", "FR0000120628")
    for isin in isins:
        reg.answers[list_url(isin)] = {"status": 503}
    reg.save()
    view = search(client, pg, flow(client, "".join(f"C{i},c{i},{n}\n" for i, n in enumerate(isins))))
    assert len(reg.calls()) == 8
    assert [n["message"] for n in view["register_notes"]] == ["French register (AMF) did not answer (503)."] * 4


def test_a_period_that_ended_by_june_of_the_next_year_passes(client, reg, pg, monkeypatch):  # AC-27
    from arp.discovery.registers import france

    monkeypatch.setattr(france, "package_period_end", lambda path: "2025-03-31")
    reg.lists(ISIN, row(40, "Document 2024", "air.zip"))
    reg.file("air.zip", PACKAGE)
    reg.save()
    [file] = search(client, pg, flow(client, AIR, year=2024))["files"]
    assert (file["check"], file["passes"]) == ("✓ Air Liquide, 2025", True)


def test_a_period_that_ended_after_june_of_the_next_year_fails(client, reg, pg, monkeypatch):  # AC-27
    from arp.discovery.registers import france

    monkeypatch.setattr(france, "package_period_end", lambda path: "2025-09-30")
    reg.lists(ISIN, row(40, "Document 2024", "air.zip"))
    reg.file("air.zip", PACKAGE)
    reg.save()
    [file] = search(client, pg, flow(client, AIR, year=2024))["files"]
    assert (file["check"], file["passes"]) == ("Year 2025, expected 2024", False)


def test_an_fr_isin_of_the_company_register_comes_before_the_latest_one(client, reg, pg):  # AC-11
    reg.lists(OTHER, row(40, "Document 2024", "o.zip"))
    reg.file("o.zip", PACKAGE)
    reg.save()
    lei = "969500MMPQVHK671GT54"
    for isin in (ISIN, OTHER, "US0378331005"):  # the US ISIN is the latest entry of the company
        fid = client.post("/api/argus/flows").json()["flow_id"]
        client.post(f"/api/argus/flows/{fid}/companies/upload", files={"file": ("u.csv", f"name,isin,lei\nAir Liquide,{isin},{lei}\n")})
    other = client.post("/api/argus/flows").json()["flow_id"]
    client.post(f"/api/argus/flows/{other}/companies/upload", files={"file": ("u.csv", f"name,lei\nAir Liquide,{lei}\n")})
    client.patch(f"/api/argus/flows/{other}", json={"source": "filings", "reporting_year": 2024})
    search(client, pg, other)
    assert [c["url"] for c in reg.calls()][0] == list_url(OTHER)


def test_the_check_command(reg, monkeypatch):  # AC-20, AC-21
    monkeypatch.setenv("ARP_FILING_REGISTERS", "fr")  # as the spec's row: the other registers have their own check lines
    get_settings.cache_clear()
    url = "https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records?limit=1"
    reg.answers[url] = {"status": 200, "body": {"results": []}}
    reg.save()
    ok = CliRunner().invoke(cli_app, ["discover", "registers"])
    assert (ok.exit_code, ok.output.strip()) == (0, "French register (AMF): ok")
    reg.answers[url] = {"status": 503}
    reg.save()
    bad = CliRunner().invoke(cli_app, ["discover", "registers"])
    assert (bad.exit_code, bad.output.strip()) == (1, "French register (AMF) did not answer (503).")


def test_a_package_that_cannot_be_loaded_is_listed(client, reg, pg):  # AC-22
    reg.lists(ISIN, row(20, "Rapport 2024", "gone.zip"))
    reg.file("gone.zip", status=404)
    reg.save()
    view = search(client, pg, flow(client, AIR))
    [note] = notes(view)
    filed = (date.today() - timedelta(days=20)).isoformat()
    assert note["state"] == "listed" and note["link"] == FILE.format("gone.zip")
    assert note["message"] == (f"French register (AMF) lists “Rapport 2024”, filed {filed}, but the download failed (404). "
                               "Open it there and add the file by hand.")
    assert view["files"] == []


def test_a_pdf_is_the_fallback_when_the_packages_hold_no_report(client, reg, pg, tmp_path):  # AC-23, AC-25
    reg.lists(ISIN, row(10, "Rapport", "bad.zip", AFAR), row(20, "Rapport financier annuel 2024", "r.pdf", AFAR))
    reg.file("bad.zip", b"not a zip")
    reg.file("r.pdf", make_pdf(tmp_path / "r.pdf", ["Air Liquide Annual Report 2024", FILLER], n_pages=2), content_type="application/pdf")
    reg.save()
    view = search(client, pg, flow(client, AIR))
    assert [f["filename"] for f in view["files"]] == ["Rapport-financier-annuel-2024-r.pdf"]
    assert view["files"][0]["passes"]
    reg.lists(OTHER, row(10, "Rapport", "bad.zip", AFAR), row(20, "Rapport financier annuel 2024", "r.pdf", AFAR))
    reg.answers[FILE.format("r.pdf")] = {"status": 404}
    reg.save()
    gone = search(client, pg, flow(client, f"Other,oth,{OTHER}\n"))
    [note] = notes(gone, "OTH")
    assert (note["state"], note["link"]) == ("listed", FILE.format("bad.zip"))  # the first file tried


def test_a_second_search_keeps_the_notes_of_the_other_companies(client, reg, pg):  # AC-24
    for i in (ISIN, OTHER):
        reg.lists(i, row(10, "Mise à disposition", "x.pdf"))
    reg.save()
    fid = flow(client, AIR + f"Other,oth,{OTHER}\n")
    search(client, pg, fid)
    view = search(client, pg, fid, "OTH")
    assert {n["company_id"] for n in view["register_notes"]} == {"AIR", "OTH"}


def test_upload_flows_ask_no_register(client, reg, pg):  # AC-91
    reg.save()
    fid = flow(client, AIR, source="upload")
    assert client.get(f"/api/argus/flows/{fid}").json()["register_notes"] == [] and reg.calls() == []


def test_an_unknown_register_name_stops_the_start(monkeypatch):
    monkeypatch.setenv("ARP_FILING_REGISTERS", "fr,xx")
    get_settings.cache_clear()
    with pytest.raises(Exception, match="known registers: fr"):
        get_settings()
    get_settings.cache_clear()


# --- the step inside the discovery pipeline, without the API (AC-17, AC-90) ---

class _NoSearch:
    async def search(self, query: str, max_results: int = 5) -> list:
        return []


def _pipeline(tmp_path, monkeypatch):
    import httpx

    from arp.config import Settings
    from arp.discovery import pipeline
    from arp.discovery.change_detector import ChangeDetector
    from arp.discovery.registers.client import RegisterSession

    asked = []

    def refuse(request):
        asked.append(str(request.url))
        return httpx.Response(500)

    settings = Settings(documents_dir=tmp_path / "documents", discovery_state_dir=tmp_path / "state", cache_dir=tmp_path / "cache")
    detector = ChangeDetector(state_dir=settings.discovery_state_dir, global_events_path=settings.documents_dir / "_events.jsonl")

    async def no_filings(company, edgar, doc_types):
        return []

    monkeypatch.setattr(pipeline, "_edgar_filings", no_filings)
    session = RegisterSession(settings, transport=httpx.MockTransport(refuse))
    return pipeline, settings, detector, session, asked


async def test_a_current_esef_filing_is_not_asked_again(tmp_path, monkeypatch):  # AC-17
    from arp.schemas.common import CompanyRef, DocType, SourceDocument

    pipeline, settings, detector, session, asked = _pipeline(tmp_path, monkeypatch)

    class Esef:
        async def fetch(self, company, doc_types):
            return [SourceDocument(company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="ESEF", full_text="x",
                                   source_url="https://filings.xbrl.org/a.zip", fiscal_period=(date.today() - timedelta(days=200)).isoformat(),
                                   sha256="a")]

    company = CompanyRef(company_id="air", name="Air Liquide", isin=ISIN, lei="969500MMPQVHK671GT54")
    result = await pipeline._discover_for_company(company, settings=settings, search_client=_NoSearch(), change_detector=detector,
                                                  doc_types=None, esef=Esef(), registers=session, web=False)
    assert asked == [] and result.register_notes == [] and len(result.documents_found) == 1


async def test_a_company_with_a_cik_gets_what_it_got_before(tmp_path, monkeypatch):  # AC-90
    from arp.schemas.common import CompanyRef, DocType
    from arp.schemas.discovery import DiscoveredDocument

    pipeline, settings, detector, session, asked = _pipeline(tmp_path, monkeypatch)
    filing = DiscoveredDocument(company_id="aapl", doc_type=DocType.ANNUAL_REPORT_10K, url="https://www.sec.gov/10-k.htm", sha256="s")

    async def one_filing(company, edgar, doc_types):
        return [filing]

    monkeypatch.setattr(pipeline, "_edgar_filings", one_filing)
    company = CompanyRef(company_id="aapl", name="Apple", cik="0000320193", isin="US0378331005")
    result = await pipeline._discover_for_company(company, settings=settings, search_client=_NoSearch(), change_detector=detector,
                                                  doc_types=None, edgar=object(), registers=session, web=False)
    assert asked == [] and result.register_notes == [] and result.documents_found == [filing]


async def test_a_register_that_raises_becomes_a_note(tmp_path, monkeypatch, caplog):
    from arp.discovery import registers
    from arp.schemas.common import CompanyRef

    pipeline, settings, detector, session, _ = _pipeline(tmp_path, monkeypatch)

    async def boom(*a, **k):
        raise RuntimeError("broken")

    monkeypatch.setitem(registers._FETCH, "fr", boom)
    result = await pipeline._discover_for_company(CompanyRef(company_id="air", name="Air", isin=ISIN), settings=settings,
                                                  search_client=_NoSearch(), change_detector=detector, doc_types=None,
                                                  registers=session, web=False)
    assert [n.message for n in result.register_notes] == ["French register (AMF) did not answer (no connection)."]
    assert any(r.exc_info and "broken" in str(r.exc_info[1]) for r in caplog.records)  # the traceback is in the log


def test_the_file_name_keeps_the_year_of_the_title():  # AC-1, AC-27
    from arp.db.doc_identity import reporting_year
    from arp.discovery.registers.names import file_title

    short = file_title("Document d'enregistrement universel 2025", "FC144619472_20260318")
    assert short == "Document-d-enregistrement-universel-2025-FC144619472_20260318" and reporting_year(short, "") == 2025
    assert reporting_year(file_title("Rapport financier annuel", "FC144619472_20260318"), "") is None
    long = file_title("Document d'enregistrement universel " * 6, "FC144619472_20260318")
    assert len(long) <= 80 and long.endswith("-FC144619472_20260318")


@pytest.mark.parametrize(("doc_types", "asked"), [(None, [["sustainability_report"]]), (["10-K"], []), (["sustainability_report"], [["sustainability_report"]])])
async def test_a_current_esef_filing_still_asks_the_register_for_the_sustainability_report(tmp_path, monkeypatch, doc_types, asked):  # AC-17
    from arp.schemas.common import CompanyRef, DocType, SourceDocument

    pipeline, settings, detector, session, _ = _pipeline(tmp_path, monkeypatch)
    seen = []

    async def spy(session, company, types, today, known):
        seen.append([t.value for t in types])
        return pipeline.RegisterResult()

    monkeypatch.setattr(pipeline, "search_registers", spy)

    class Esef:
        async def fetch(self, company, doc_types):
            return [SourceDocument(company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="ESEF", full_text="x",
                                   source_url="https://filings.xbrl.org/a.zip", fiscal_period=(date.today() - timedelta(days=200)).isoformat(),
                                   sha256="a")]

    company = CompanyRef(company_id="air", name="Air Liquide", isin=ISIN, lei="969500MMPQVHK671GT54")
    await pipeline._discover_for_company(company, settings=settings, search_client=_NoSearch(), change_detector=detector,
                                         doc_types=[DocType(t) for t in doc_types] if doc_types else None, esef=Esef(),
                                         registers=session, web=False)
    assert seen == asked


def test_a_title_with_two_years_is_stored_under_the_year_of_the_period_end(client, reg, pg, monkeypatch):  # AC-27
    from arp.db.doc_identity import reporting_year
    from arp.discovery.registers import france

    monkeypatch.setattr(france, "package_period_end", lambda path: "2026-03-31")
    reg.lists(ISIN, row(40, "Document d'enregistrement universel 2025-2026", "air.zip"))
    reg.file("air.zip", PACKAGE)
    reg.save()
    [file] = search(client, pg, flow(client, AIR, year=2025))["files"]
    assert reporting_year(file["filename"], "") == 2026 and "2025" not in file["filename"]
    assert (file["check"], file["passes"]) == ("✓ Air Liquide, 2026", True)
    assert reporting_year("Document-d-enregistrement-universel-2025-2026-air", "") is None  # what it was before


def test_a_long_title_keeps_its_year_and_number(client, reg, pg, monkeypatch):  # AC-27
    from arp.db.doc_identity import reporting_year
    from arp.discovery.registers import france

    monkeypatch.setattr(france, "package_period_end", lambda path: "2026-03-31")
    title = "REMY COINTREAU DOCUMENT D'ENREGISTREMENT 2025-2026 INCLUANT LE RAPPORT FINANCIER ANNUEL ET LE RAPPORT DE GESTION"
    reg.lists(ISIN, row(40, title, "FC953635280_20260630.zip"))
    reg.file("FC953635280_20260630.zip", PACKAGE)
    reg.save()
    [file] = search(client, pg, flow(client, AIR, year=2025))["files"]
    assert len(Path(file["filename"]).stem) <= 80 and reporting_year(file["filename"], "") == 2026
    assert file["filename"].endswith("-2026-FC953635280_20260630.zip")
