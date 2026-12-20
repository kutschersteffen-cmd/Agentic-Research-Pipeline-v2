"""Parsers of the document-source prototype. Files in tests/fixtures/argus_sources/ are live responses recorded on
2026-12-20; inline payloads (MOPS, SGX, SEDAR+) are still assumed formats, since those sites block the cloud container."""

import asyncio
import json
from pathlib import Path

import httpx

from arp.domains.argus.sources import asx, cninfo, hkex, india, mops, nsm, sedar, sgx
from arp.domains.argus.sources.base import Issuer, kind_from_title
from arp.domains.argus.sources.crawler import IssuerWebsite, candidates

FIXTURES = Path(__file__).parent / "fixtures" / "argus_sources"


def _fixture(name: str) -> Path:
    return FIXTURES / name


def _json(name: str) -> dict:
    return json.loads(_fixture(name).read_text(encoding="utf-8"))


def test_kind_from_title_covers_catalogue_kinds():
    assert kind_from_title("Annual Report 2025") == "annual_report"
    assert kind_from_title("贵州茅台2024年年度报告") == "annual_report"
    assert kind_from_title("2024年度社会责任报告") == "sustainability_report"
    assert kind_from_title("Green Bond Allocation Report 2025") == "allocation_report"
    assert kind_from_title("Green Finance Framework") == "green_bond_framework"
    assert kind_from_title("Second Party Opinion by Sustainalytics") == "second_party_opinion"
    assert kind_from_title("Climate Transition Plan") == "transition_plan"
    assert kind_from_title("Notice of dividend") == "other"


def test_hkex_live_rows_merge_one_file_filed_twice():
    assert (
        hkex.stock_id_from('callback({"more":"1","stockInfo":[{"stockId":5,"code":"00005","name":"HSBC HOLDINGS"}]});', "5")
        == "5"
    )
    hsbc = hkex.merge(
        hkex.parse(_json("hkex_00005_annual_2025.json"), "HSBC", "annual_report")
        + hkex.parse(_json("hkex_00005_esg_2025.json"), "HSBC", "sustainability_report")
    )
    assert len(hsbc) == 1 and hsbc[0].kind == "annual_report" and hsbc[0].extra == {"also": ["sustainability_report"]}
    assert hsbc[0].url.endswith("/sehk/2025/0321/2025032100085.pdf") and str(hsbc[0].published) == "2025-03-21"
    ckh = hkex.parse(_json("hkex_00001_esg_2025.json"), "CKH", "sustainability_report")
    assert [f.title for f in ckh] == ["2024 SUSTAINABILITY REPORT"]


def test_cninfo_skips_summaries():
    assert cninfo.org_id_from([{"code": "600519", "orgId": "gssh0600519"}], "600519") == "gssh0600519"
    payload = {
        "announcements": [
            {
                "announcementTitle": "贵州茅台2024年年度报告",
                "announcementTime": 1743638400000,
                "adjunctUrl": "finalpage/2025-04-03/1.PDF",
            },
            {
                "announcementTitle": "贵州茅台2024年年度报告摘要",
                "announcementTime": 1743638400000,
                "adjunctUrl": "finalpage/2025-04-03/2.PDF",
            },
        ]
    }
    got = cninfo.parse(payload, "Kweichow Moutai")
    assert len(got) == 1 and got[0].kind == "annual_report" and got[0].url.endswith("1.PDF") and got[0].language == "zh"


def test_asx_live_list_keeps_reports_of_the_year():
    got = asx.parse(_fixture("asx_bhp_2025.html").read_text(), "BHP", 2025)
    assert {f.title for f in got} == {"2025 US Annual Report (Form 20-F)", "BHP Appendix 4E and 2025 Annual Report"}
    assert all(f.kind == "annual_report" and "idsId=" in f.url for f in got)
    assert asx.parse(_fixture("asx_bhp_2025.html").read_text(), "BHP", 2024) == []


def test_cninfo_live_annual_and_esg_search():
    annual = cninfo.parse(_json("cninfo_600519_annual_2025.json"), "Kweichow Moutai")
    assert [(f.title, f.language) for f in annual] == [
        ("贵州茅台2024年年度报告", "zh"),
        ("贵州茅台2024年年度报告（英文版）", "en"),
    ]
    esg = cninfo.parse(_json("cninfo_600519_search_esg_2025.json"), "Kweichow Moutai")
    assert {f.kind for f in esg} == {"sustainability_report"} and len(esg) == 2
    assert all("<em>" not in f.title for f in esg)


def test_india_live_bse_and_nse():
    assert [f.url[-12:] for f in india.parse_bse(_json("bse_500325.json"), "Reliance", 2025)] == ["0b0ba524d2ce.pdf"[-12:]]
    nse = india.parse_nse(_json("nse_reliance.json"), "Reliance", 2025)
    assert len(nse) == 1 and "RELIANCE_2024_2025" in nse[0].url


def test_india_fiscal_years():
    bse = {
        "Table": [
            {"Year": "2024-2025", "PDFDownload": "https://www.bseindia.com/bseplus/AnnualReport/500325/a.pdf"},
            {"Year": "2023-2024", "PDFDownload": "https://www.bseindia.com/bseplus/AnnualReport/500325/b.pdf"},
        ]
    }
    assert [f.url[-5:] for f in india.parse_bse(bse, "Reliance", 2025)] == ["a.pdf"]
    nse = {"data": [{"fromYr": "2024", "toYr": "2025", "fileName": "https://nsearchives.nseindia.com/annual_reports/AR_1.pdf"}]}
    assert india.parse_nse(nse, "Reliance", 2025)[0].kind == "annual_report"


def test_mops_file_names():
    html = "<td>2024_2330_20250606F04.pdf</td><td>2024_2330_20250606F04.pdf</td><td>2024_2330_20250527F01.pdf</td>"
    got = mops.parse(html, "TSMC")
    assert len(got) == 2 and {f.language for f in got} == {"en", "zh"}
    assert mops.roc_year(2024) == 113


def test_sgx_category_fallback():
    payload = {
        "data": [
            {
                "title": "Annual Report",
                "submission_date": "20250401",
                "category_name": "Annual Reports and Related Documents",
                "url": "https://links.sgx.com/1.0.0/corporate-announcements/X/1",
            },
            {
                "title": "Sustainability Report 2024",
                "submission_date": "20250401",
                "category_name": "Annual Reports and Related Documents",
                "url": "https://links.sgx.com/1.0.0/corporate-announcements/X/2",
            },
        ]
    }
    assert [f.kind for f in sgx.parse(payload, "DBS")] == ["annual_report", "sustainability_report"]


def test_nsm_live_hits_keep_report_files():
    q = nsm.query("549300MKFYEKVRWML317", 2024)
    assert q["criteriaObj"]["criteria"] == [{"name": "lei", "value": "549300MKFYEKVRWML317"}]
    assert q["criteriaObj"]["dateCriteria"][0]["value"]["from"].startswith("2025-01-01")
    got = nsm.parse(_json("nsm_unilever_2025.json"), "Unilever")
    assert [f.title for f in got] == [
        "Unilever PLC Annual Report on Form 20-F 2024",
        "Unilever PLC Annual Report and Accounts 2024",
    ]
    assert got[1].extra == {"format": "esef"} and got[1].url.endswith(".zip")


def test_sedar_result_table():
    html = """<table><tbody>
      <tr><td><a href="/doc/1">Annual information form - English</a></td><td>Royal Bank</td><td>04 Dec 2025</td></tr>
      <tr><td><a href="/doc/2">Material change report</a></td><td>Royal Bank</td><td>05 Dec 2025</td></tr>
    </tbody></table>"""
    got = sedar.parse(html, "Royal Bank")
    assert len(got) == 1 and got[0].kind == "annual_report" and str(got[0].published) == "2025-12-04"


def test_crawler_page_candidates():
    html = """<a href="/files/green-bond-framework-2024.pdf">Green Bond Framework</a>
              <a href="/files/allocation-and-impact-report-2025.pdf">Allocation and impact report 2025</a>
              <a href="/files/annual-report-2019.pdf">Annual report 2019</a>
              <a href="/investors/debt">Debt investors</a>
              <a href="https://other.example/report.pdf">Annual report 2025</a>"""
    docs, follow = candidates(html, "https://www.issuer.example/investors", "Issuer", 2025)
    assert [d.kind for d in docs] == ["green_bond_framework", "allocation_report", "annual_report"]
    assert "https://www.issuer.example/investors/debt" in follow


def test_crawler_respects_robots_and_follows_hints():
    pages = {
        "/robots.txt": ("text/plain", "User-agent: *\nDisallow: /private"),
        "/": ("text/html", '<a href="/sustainability">Sustainability</a><a href="/private/x">Private</a>'),
        "/sustainability": ("text/html", '<a href="/s/sustainability-report-2025.pdf">Sustainability report 2025</a>'),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        ctype, body = pages.get(request.url.path, ("text/html", ""))
        return httpx.Response(200 if request.url.path in pages else 404, text=body, headers={"content-type": ctype})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:

            async def no_sleep(_):
                return None

            return await IssuerWebsite(sleep=no_sleep).find(client, Issuer("X", "", "CH", "https://issuer.example"), 2025)

    got = asyncio.run(run())
    assert [f.url for f in got] == ["https://issuer.example/s/sustainability-report-2025.pdf"]
