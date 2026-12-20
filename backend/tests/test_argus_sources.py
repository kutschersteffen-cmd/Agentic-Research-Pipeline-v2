"""Parsers of the document-source prototype. The sample payloads follow the formats each register is assumed to
return (see the module docstrings); they get replaced by recorded live responses on the first live run."""

import asyncio
import json

import httpx

from arp.domains.argus.sources import asx, cninfo, hkex, india, mops, nsm, sedar, sgx
from arp.domains.argus.sources.base import Issuer, kind_from_title
from arp.domains.argus.sources.crawler import IssuerWebsite, candidates


def test_kind_from_title_covers_catalogue_kinds():
    assert kind_from_title("Annual Report 2025") == "annual_report"
    assert kind_from_title("贵州茅台2024年年度报告") == "annual_report"
    assert kind_from_title("2024年度社会责任报告") == "sustainability_report"
    assert kind_from_title("Green Bond Allocation Report 2025") == "allocation_report"
    assert kind_from_title("Green Finance Framework") == "green_bond_framework"
    assert kind_from_title("Second Party Opinion by Sustainalytics") == "second_party_opinion"
    assert kind_from_title("Climate Transition Plan") == "transition_plan"
    assert kind_from_title("Notice of dividend") == "other"


def test_hkex_stock_id_and_rows():
    assert (
        hkex.stock_id_from('callback({"more":"1","stockInfo":[{"stockId":7609,"code":"00005","name":"HSBC"}]});', "5") == "7609"
    )
    rows = [
        {
            "TITLE": "Annual Report 2024",
            "LONG_TEXT": "Financial Statements/ESG Information - [Annual Report]",
            "DATE_TIME": "25/03/2025 16:30",
            "FILE_LINK": "/listedco/listconews/sehk/2025/0325/a.pdf",
        },
        {
            "TITLE": "ESG Report 2024",
            "LONG_TEXT": "[Environmental, Social and Governance Information/Report]",
            "DATE_TIME": "25/03/2025 16:31",
            "FILE_LINK": "/listedco/listconews/sehk/2025/0325/b.pdf",
        },
    ]
    got = hkex.parse({"result": json.dumps(rows)}, "HSBC")
    assert [f.kind for f in got] == ["annual_report", "sustainability_report"]
    assert got[0].url == "https://www1.hkexnews.hk/listedco/listconews/sehk/2025/0325/a.pdf"
    assert str(got[0].published) == "2025-03-25"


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


def test_asx_keeps_reports_of_the_year():
    payload = {
        "data": {
            "items": [
                {
                    "date": "2025-08-19T08:00:00Z",
                    "headline": "Annual Report 2025",
                    "announcementTypes": ["ANNUAL REPORT"],
                    "documentKey": "2924-02982323-6A1",
                },
                {
                    "date": "2025-08-19T08:01:00Z",
                    "headline": "Appendix 4E",
                    "announcementTypes": ["PRELIMINARY FINAL REPORT"],
                    "documentKey": "2924-02982324-6A1",
                },
                {
                    "date": "2021-08-19T08:00:00Z",
                    "headline": "Annual Report 2021",
                    "announcementTypes": ["ANNUAL REPORT"],
                    "documentKey": "2924-01-6A1",
                },
            ]
        }
    }
    got = asx.parse(payload, "BHP", 2025)
    assert [f.title for f in got] == ["Annual Report 2025"]
    assert got[0].url.endswith("idsId=02982323")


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


def test_nsm_query_and_hits():
    q = nsm.query("549300ABC", 2025)
    assert q["criteriaObj"]["criteria"][0]["value"][1] == "549300ABC"
    payload = {
        "hits": {
            "hits": [
                {
                    "_source": {
                        "title": "Annual Financial Report",
                        "type": "Annual Financial Report",
                        "download_link": "NSM/RNS/x.html",
                        "submitted_date": "2025-03-20T07:00:00Z",
                    }
                },
                {
                    "_source": {
                        "title": "Transaction in Own Shares",
                        "type": "Transaction in Own Shares",
                        "download_link": "NSM/RNS/y.html",
                        "submitted_date": "2025-03-21T07:00:00Z",
                    }
                },
            ]
        }
    }
    got = nsm.parse(payload, "Unilever")
    assert len(got) == 1 and got[0].url == "https://data.fca.org.uk/artefacts/NSM/RNS/x.html"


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
