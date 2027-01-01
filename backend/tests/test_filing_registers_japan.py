"""Slice 3 of spec national-filing-registers: the Japanese register EDINET in Argus step 2 (AC-50..67)."""

import io
import json
import logging
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api.main import app
from arp.argus.documents import check_text
from arp.cli import app as cli_app
from arp.config import get_settings
from arp.discovery.registers import japan
from arp.discovery.registers.japan import API, CODE_LIST_URL, OPENFIGI_URL, latest_year_end, report_days, tokyo_code
from tests.job_helpers import run_queued
from tests.pdf_fixtures import FILLER, make_pdf

KEY = "kx-test-0123456789"  # gitleaks:allow
ISIN, OTHER_ISIN = "JP3633400001", "JP3435000009"
TODAY = date.today()
NO_RESULTS = {"metadata": {"status": "200"}, "results": []}


def month_end_110_days_ago() -> date:
    """The last month end at least 110 days ago: its reports are due from 86 to 105 days after it, up to five days ago."""
    t = TODAY - timedelta(days=110)
    return t if (t + timedelta(days=1)).day == 1 else t.replace(day=1) - timedelta(days=1)


YEAR_END = month_end_110_days_ago()
FILED = next(d for n in range(86, 100) if (d := YEAR_END + timedelta(days=n)).weekday() < 5)  # the first weekday from day 86
PERIOD_END = YEAR_END.isoformat()


def day_url(day: date) -> str:
    return f"{API}/documents.json?date={day.isoformat()}&type=2"


def pdf_url(doc_id: str) -> str:
    return f"{API}/documents/{doc_id}?type=2"


def annual(doc_id: str, edinet: str, filed: date = FILED, period_end: str = PERIOD_END, **more) -> dict:
    return {"docID": doc_id, "edinetCode": edinet, "docTypeCode": "120", "periodEnd": period_end, "docDescription": "有価証券報告書",
            "submitDateTime": f"{filed.isoformat()} 15:00", "withdrawalStatus": "0", **more}


def code_list(*companies: tuple[str, str, str]) -> bytes:
    """Edinetcode.zip: the date line, the column names, then (EDINET code, year end, securities code) per company."""
    head = [f"ダウンロード実行日,{TODAY},件数,{len(companies)}", "ＥＤＩＮＥＴコード," + ",".join(f"列{i}" for i in range(1, 13))]
    rows = [f"{e},内国法人,上場,有,100,{year_end},社名,Name,ナマエ,所在地,輸送用機器,{code},1234" for e, year_end, code in companies]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("EdinetcodeDlInfo.csv", "\r\n".join(head + rows).encode("cp932"))
    return out.getvalue()


def lines(folder: Path) -> list[dict]:
    path = folder / "calls.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


class Edinet:
    """A stand-in `registers.json` for EDINET and OpenFIGI, and the calls made against it."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.answers = folder, {}
        month_day = f"{YEAR_END.month}月{YEAR_END.day}日"
        self.codes = [("E02144", month_day, "72030"), ("E01777", month_day, "67580")]
        self.figi({"data": [{"ticker": "7203"}]})
        self.empty_days()

    def figi(self, *answers: dict, status: int = 200) -> None:
        self.answers[OPENFIGI_URL] = [{"status": status, "body": [a]} for a in answers] if len(answers) > 1 else {"status": status, "body": list(answers)}

    def empty_days(self) -> None:
        for back in (0, 1):  # the days of the latest year end, and of the one before
            for day in report_days(latest_year_end(YEAR_END.month, YEAR_END.day, TODAY, back), TODAY):
                self.answers[day_url(day)] = {"status": 200, "body": NO_RESULTS}

    def day(self, day: date, *results: dict) -> None:
        self.answers[day_url(day)] = {"status": 200, "body": {"metadata": {"status": "200"}, "results": list(results)}}

    def pdf(self, doc_id: str, **entry) -> None:
        (self.folder / f"{doc_id}.pdf").write_bytes(make_pdf(self.folder / "tmp.pdf", ["Toyota 有価証券報告書", FILLER], n_pages=2).read_bytes())
        self.answers[pdf_url(doc_id)] = {"status": 200, "headers": {"content-type": "application/pdf"}, "file": f"{doc_id}.pdf", **entry}

    def save(self) -> None:
        (self.folder / "tmp.zip").write_bytes(code_list(*self.codes))
        self.answers[CODE_LIST_URL] = {"status": 200, "file": "tmp.zip"}
        (self.folder / "registers.json").write_text(json.dumps(self.answers))

    def calls(self, kind: str = "register") -> list[dict]:
        return [c for c in lines(self.folder) if c["kind"] == kind]

    def urls(self) -> list[str]:
        return [c["url"] for c in self.calls()]

    def day_requests(self) -> list[str]:
        return [u for u in self.urls() if "documents.json" in u]


@pytest.fixture
def reg(pg, tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    folder.mkdir()
    for name, value in {"STANDINS_DIR": folder, "DOCUMENTS_DIR": tmp_path / "docs", "RUNS_DIR": tmp_path / "runs",
                        "DISCOVERY_STATE_DIR": tmp_path / "state", "CACHE_DIR": tmp_path / "cache", "ESEF_ENABLED": "false",
                        "DOCUMENT_STORE_DIR": tmp_path / "store", "EDINET_API_KEY": KEY}.items():
        monkeypatch.setenv(f"ARP_{name}", str(value))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ARP_FILING_REGISTERS", raising=False)
    get_settings.cache_clear()
    yield Edinet(folder)
    get_settings.cache_clear()


@pytest.fixture
def client(reg):
    return TestClient(app)


def flow(client, companies: str, year: int = YEAR_END.year, source: str = "filings") -> str:
    fid = client.post("/api/argus/flows").json()["flow_id"]
    assert client.post(f"/api/argus/flows/{fid}/companies/upload",
                       files={"file": ("u.csv", "name,company_id,isin,ticker\n" + companies)}).status_code == 200
    assert client.patch(f"/api/argus/flows/{fid}", json={"reporting_year": year, "source": source}).status_code == 200
    return fid


def search(client, pg, fid: str, company_id: str | None = None) -> dict:
    r = client.post(f"/api/argus/flows/{fid}/documents/find", json={"company_id": company_id} if company_id else None)
    assert r.status_code == 200, r.text
    run_queued(pg)
    return client.get(f"/api/argus/flows/{fid}").json()


def notes(view: dict, company_id: str = "TOYOTA") -> list[dict]:
    return [n for n in view["register_notes"] if n["company_id"] == company_id]


TOYOTA = f"Toyota,toyota,{ISIN},\n"
SONY_ISIN = "JP3435000009"
SONY = f"Sony,sony,{SONY_ISIN},6758\n"


def test_without_a_key_nothing_is_asked(client, reg, pg, monkeypatch):  # AC-50
    monkeypatch.delenv("ARP_EDINET_API_KEY")
    get_settings.cache_clear()
    reg.save()
    view = search(client, pg, flow(client, TOYOTA))
    assert reg.calls() == []
    assert [n["message"] for n in notes(view)] == ["Japanese register (EDINET) needs a key: set ARP_EDINET_API_KEY."]
    assert notes(view)[0]["state"] == "needs_key"


def test_the_days_are_read_back_from_the_due_date_until_the_report_is_found(client, reg, pg):  # AC-51, AC-59, AC-61
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.pdf("S100TOYO")
    reg.save()
    view = search(client, pg, flow(client, TOYOTA))
    [file] = view["files"]
    assert file["doc_type"] == "10-K" and file["source"] == "filings" and file["filename"].endswith(".pdf")
    assert (file["check"], file["passes"]) == (f"✓ Toyota, {YEAR_END.year}", True)
    [note] = notes(view)
    assert (note["state"], note["message"]) == ("loaded", f"Japanese register (EDINET): annual report filed {FILED}.")
    asked = reg.day_requests()
    start = YEAR_END + timedelta(days=105)
    days = [start - timedelta(days=n) for n in range((start - FILED).days + 1) if (start - timedelta(days=n)).weekday() < 5]
    assert asked == [day_url(d) for d in days] and all(date.fromisoformat(d.split("date=")[1][:10]).weekday() < 5 for d in asked)
    assert reg.calls()[-1]["url"] == pdf_url("S100TOYO") and reg.calls()[-1]["key"] is True


def test_two_companies_read_each_day_once_and_a_second_search_reads_none(client, reg, pg):  # AC-52, AC-53
    reg.day(FILED, annual("S100TOYO", "E02144"), annual("S100SONY", "E01777"))
    reg.pdf("S100TOYO")
    reg.pdf("S100SONY")
    reg.save()
    search(client, pg, flow(client, TOYOTA + SONY))
    asked = reg.day_requests()
    assert len(asked) == len(set(asked)) > 0
    before = len(reg.calls())
    search(client, pg, flow(client, f"Toyota Two,toyota2,{ISIN},7203\n"))
    assert [u for u in reg.urls()[before:] if "documents.json" in u] == []


def test_the_company_code_comes_from_openfigi_once(client, reg, pg):  # AC-54, AC-55
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.pdf("S100TOYO")
    reg.save()
    assert len(search(client, pg, flow(client, TOYOTA))["files"]) == 1
    assert reg.urls().count(OPENFIGI_URL) == 1
    search(client, pg, flow(client, f"Toyota Two,toyota2,{ISIN},\n"))
    assert reg.urls().count(OPENFIGI_URL) == 1  # kept: registers.json is unchanged
    reg.figi({"warning": "No identifier found."})
    reg.save()
    gone = search(client, pg, flow(client, f"Nobody,nobody,{OTHER_ISIN},\n"))
    assert [(n["state"], n["message"]) for n in notes(gone, "NOBODY")] == [("not_mapped", f"Japanese register (EDINET): no company found for ISIN {OTHER_ISIN}.")]


def test_a_ticker_that_looks_like_a_tokyo_code_replaces_openfigi(client, reg, pg):  # decision 8, AC-63
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.pdf("S100TOYO")
    reg.save()
    search(client, pg, flow(client, f"Toyota,toyota,{ISIN},7203.T\n"))
    assert OPENFIGI_URL not in reg.urls() and pdf_url("S100TOYO") in reg.urls()
    other = search(client, pg, flow(client, f"Toyota Two,toyota2,{ISIN},TM\n"))  # "TM" is not a Tokyo code: OpenFIGI answers 7203
    assert OPENFIGI_URL in reg.urls() and len(other["files"]) == 1


def test_a_key_the_register_refuses_ends_the_requests_of_the_run(client, reg, pg):  # AC-56
    for day in report_days(YEAR_END, TODAY):
        reg.answers[day_url(day)] = {"status": 200, "body": {"StatusCode": 401, "message": "Access denied"}}
    reg.save()
    view = search(client, pg, flow(client, TOYOTA + SONY))
    assert {n["message"] for n in view["register_notes"]} == {"Japanese register (EDINET) refused the key in ARP_EDINET_API_KEY."}
    assert len(reg.day_requests()) == 1


def test_the_key_is_in_no_log_file_answer_or_link(client, reg, pg, caplog, tmp_path):  # AC-57
    caplog.set_level(logging.DEBUG)
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.pdf("S100TOYO")
    reg.answers[pdf_url("S100GONE")] = {"status": 404}
    reg.save()
    fid = flow(client, TOYOTA)
    view = search(client, pg, fid)
    check = CliRunner().invoke(cli_app, ["discover", "registers"])
    texts = [json.dumps(view), json.dumps(client.get(f"/api/argus/flows/{fid}").json()), check.output, caplog.text,
             (reg.folder / "calls.jsonl").read_text()]
    texts += [p.read_text(errors="ignore") for p in (tmp_path / "docs").rglob("*.jsonl")]
    assert not [t for t in texts if KEY in t]


def test_a_withdrawn_report_is_not_loaded(client, reg, pg):  # AC-58
    reg.day(FILED, {"docID": "S100TOYO", "edinetCode": "E02144", "docTypeCode": None, "withdrawalStatus": "2", "periodEnd": None})
    reg.save()
    view = search(client, pg, flow(client, TOYOTA))
    assert view["files"] == []
    assert [(n["state"], n["message"]) for n in notes(view)] == [("none", "Japanese register (EDINET): no annual report filed in the last 18 months.")]


def test_the_previous_year_is_read_when_the_latest_one_has_no_report(client, reg, pg):
    older_end = latest_year_end(YEAR_END.month, YEAR_END.day, TODAY, 1)
    filed = older_end + timedelta(days=90)
    filed += timedelta(days=(7 - filed.weekday()) % 7 if filed.weekday() > 4 else 0)
    reg.answers[day_url(filed)] = {"status": 200, "body": {"metadata": {"status": "200"}, "results": [annual("S100OLD", "E02144", filed, older_end.isoformat())]}}
    reg.pdf("S100OLD")
    reg.save()
    view = search(client, pg, flow(client, TOYOTA, year=older_end.year))
    [file] = view["files"]
    assert file["year"] == older_end.year


def test_the_year_check_follows_the_period_end():  # AC-62
    assert check_text("identifier", 2026, "X", 2025, "2026-03-31") == ("✓ X, 2026", True)
    assert check_text("identifier", 2025, "X", 2024, "2025-09-30") == ("Year 2025, expected 2024", False)


def test_openfigi_that_does_not_answer_is_a_note(client, reg, pg):  # AC-64
    reg.answers[OPENFIGI_URL] = {"status": 503}
    reg.save()
    view = search(client, pg, flow(client, TOYOTA))
    assert [n["message"] for n in notes(view)] == ["Japanese register (EDINET): OpenFIGI did not answer (503), so the company code is unknown."]
    assert [w["seconds"] for w in reg.calls("register_wait")] == [5, 10, 20]


def test_a_day_that_does_not_answer_is_tried_again_in_the_next_search(client, reg, pg):  # AC-65
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.pdf("S100TOYO")
    top = report_days(YEAR_END, TODAY)[0]
    reg.answers[day_url(top)] = {"status": 503}
    reg.save()
    fid = flow(client, TOYOTA)
    assert [n["message"] for n in notes(search(client, pg, fid))] == ["Japanese register (EDINET) did not answer (503)."]
    reg.answers[day_url(top)] = {"status": 200, "body": NO_RESULTS}
    reg.save()
    assert [n["state"] for n in notes(search(client, pg, fid))] == ["loaded"]


def test_a_429_inside_a_200_answer_waits_and_then_gives_up(client, reg, pg):
    top = report_days(YEAR_END, TODAY)[0]
    reg.answers[day_url(top)] = {"status": 200, "body": {"StatusCode": 429, "message": "Too many"}}
    reg.save()
    view = search(client, pg, flow(client, TOYOTA))
    assert [n["message"] for n in notes(view)] == ["Japanese register (EDINET) did not answer (429)."]
    assert [w["seconds"] for w in reg.calls("register_wait")][-3:] == [5, 10, 20]
    assert reg.urls().count(day_url(top)) == 4


def test_a_report_that_cannot_be_loaded_is_listed(client, reg, pg):  # AC-66
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.answers[pdf_url("S100TOYO")] = {"status": 404}
    reg.save()
    view = search(client, pg, flow(client, TOYOTA))
    [note] = notes(view)
    assert note["state"] == "listed" and note["link"] == pdf_url("S100TOYO") and "(404)" in note["message"]
    assert view["files"] == []


def test_an_error_body_instead_of_a_pdf_is_no_report(client, reg, pg):
    reg.day(FILED, annual("S100TOYO", "E02144"))
    reg.answers[pdf_url("S100TOYO")] = {"status": 200, "headers": {"content-type": "application/json"}, "body": {"StatusCode": 404}}
    reg.save()
    [note] = notes(search(client, pg, flow(client, TOYOTA)))
    assert (note["state"], "(404)" in note["message"]) == ("listed", True)


def test_the_check_command(reg):
    from arp.discovery.registers.japan import check_url

    url = check_url()
    reg.answers[url] = {"status": 200, "body": NO_RESULTS}
    reg.save()
    runner = CliRunner()
    ok = runner.invoke(cli_app, ["discover", "registers"])
    assert ok.output.splitlines()[-1] == "Japanese register (EDINET): ok"
    reg.answers[url] = {"status": 200, "body": {"StatusCode": 401}}
    reg.save()
    bad = runner.invoke(cli_app, ["discover", "registers"])
    assert (bad.exit_code, bad.output.splitlines()[-1]) == (1, "Japanese register (EDINET) refused the key in ARP_EDINET_API_KEY.")


def test_the_check_command_without_a_key_asks_nothing(reg, monkeypatch):
    monkeypatch.delenv("ARP_EDINET_API_KEY")
    get_settings.cache_clear()
    reg.save()
    result = CliRunner().invoke(cli_app, ["discover", "registers"])
    assert result.output.splitlines()[-1] == "Japanese register (EDINET) needs a key: set ARP_EDINET_API_KEY."
    assert [c for c in reg.calls() if c["register"] == "jp"] == []


def test_tokyo_tickers_and_year_ends():
    assert [tokyo_code(t) for t in ("7203", "7203.T", "285A", "7203 JT", "TM", "AAPL", None)] == ["7203", "7203", "285A", "7203", None, None, None]
    assert latest_year_end(3, 31, date(2026, 12, 29)) == date(2026, 3, 31)
    assert latest_year_end(12, 31, date(2026, 12, 29)) == date(2025, 12, 31)
    assert latest_year_end(2, 29, date(2026, 12, 29)) == date(2026, 2, 28)
    assert latest_year_end(3, 31, date(2026, 12, 29), back=1) == date(2025, 3, 31)
    window = report_days(date(2026, 3, 31), date(2026, 12, 29))
    assert window[0] == date(2026, 7, 14) and window[-1] == date(2026, 4, 30) and all(d.weekday() < 5 for d in window)
    assert report_days(date(2026, 12, 20), date(2026, 12, 29)) == []  # the report is not due yet


def test_a_young_day_is_read_once_per_run_and_again_in_the_next(client, reg, pg, monkeypatch):  # AC-52, J5
    monkeypatch.setattr(japan, "_YOUNG_DAYS", 10_000)  # every day of the test counts as young: kept for the run only
    reg.day(FILED, annual("S100TOYO", "E02144"), annual("S100SONY", "E01777"))
    reg.pdf("S100TOYO")
    reg.pdf("S100SONY")
    reg.save()
    fid = flow(client, TOYOTA + SONY)
    search(client, pg, fid)
    first = reg.day_requests()
    assert len(first) == len(set(first)) > 0
    search(client, pg, fid)
    assert len(reg.day_requests()) == 2 * len(first)


def test_an_unreadable_code_list_is_asked_once_per_run_and_not_kept(client, reg, pg):  # review S4, J-leftover
    reg.save()
    reg.answers[CODE_LIST_URL] = {"status": 200, "body": "<html>maintenance</html>"}
    (reg.folder / "registers.json").write_text(json.dumps(reg.answers))
    view = search(client, pg, flow(client, TOYOTA + SONY))
    assert reg.urls().count(CODE_LIST_URL) == 1
    assert {n["state"] for n in view["register_notes"]} == {"unavailable"}
    reg.save()  # the register is back (registers.json changed, so a kept copy would not count either)
    assert len(search(client, pg, flow(client, TOYOTA))["register_notes"]) >= 1 and reg.urls().count(CODE_LIST_URL) == 2


def test_a_code_list_damaged_inside_is_not_readable():  # review M1
    from arp.discovery.registers.japan import _readable_code_list

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:  # a deflated member: damage in its data is a zlib error
        z.writestr("EdinetcodeDlInfo.csv", "".join(f"E{i:05d},内国法人,上場,有,{i * 7},3月31日,社名,N,ナ,所在地,輸送用機器,{i}0,1\r\n" for i in range(400)).encode("cp932"))
    good = out.getvalue()
    damaged = bytearray(good)
    damaged[60:64] = b"\xff\xff\xff\xff"  # inside the member's data, the directory at the end stays intact
    assert _readable_code_list(good) and not _readable_code_list(bytes(damaged))
