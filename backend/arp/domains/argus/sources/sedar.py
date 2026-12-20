"""SEDAR+ (Canada). SEDAR+ has no JSON search behind its pages: results come as server-rendered HTML for a
session the site opens itself, and the site sits behind bot protection. The prototype therefore drives a real
browser (Playwright, already installed in the corporate image for E2E) and reads the result table.

Not checked live: on 2026-12-20 the search page answered a headless browser with a Radware captcha. We don't solve
captchas, so SEDAR+ needs either access agreed with the CSA or the issuer-website crawler for Canada."""

from __future__ import annotations

from datetime import datetime

from bs4 import BeautifulSoup

from .base import Filing, Issuer, kind_from_title

SEARCH = "https://www.sedarplus.ca/csa-party/service/create.html?targetAppCode=csa-party&service=searchDocuments&_locale=en"
WANTED = ("annual report", "annual information form", "audited annual financial statements", "esg", "sustainability")


def parse(html: str, issuer: str) -> list[Filing]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for row in soup.select("table tbody tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all("td")]
        link = row.find("a", href=True)
        if not link or len(cells) < 3:
            continue
        title = link.get_text(" ", strip=True)
        if not any(w in title.lower() for w in WANTED):
            continue
        published = None
        for c in cells:
            try:
                published = datetime.strptime(c[:11], "%d %b %Y").date()
                break
            except ValueError:
                continue
        out.append(Filing("sedar", issuer, title, kind_from_title(title), link["href"], published, "en"))
    return out


class SedarPlus:
    name = "sedar"
    countries = ("CA",)

    async def find(self, client, issuer: Issuer, year: int) -> list[Filing]:  # client unused: needs a browser
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page()
            await page.goto(SEARCH)
            await page.fill("input[name='ProfileName'], input[aria-label*='Profile']", issuer.name)
            await page.fill("input[name='SubmissionDate'], input[aria-label*='From']", f"01/01/{year}")
            await page.fill("input[name='SubmissionDate2'], input[aria-label*='To']", f"31/12/{year + 1}")
            await page.click("button:has-text('Search')")
            await page.wait_for_selector("table tbody tr", timeout=30_000)
            html = await page.content()
            await browser.close()
        return parse(html, issuer.name)
