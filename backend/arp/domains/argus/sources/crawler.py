"""Issuer-website crawler: finds the documents no register holds (sustainability reports, transition plans,
green bond frameworks, SPOs, allocation and impact reports, presentations) on the issuer's own site.

Bounded and polite: same site only, robots.txt respected, a fixed delay per request, a page cap. A link counts
when its text or URL names a catalogue kind and it points to a PDF; the year must match when the link names one."""

from __future__ import annotations

import asyncio
import re
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from .base import GREEN_BOND_FRAMEWORK, OTHER, SECOND_PARTY_OPINION, USER_AGENT, Filing, Issuer, kind_from_title

SEED_PATHS = (
    "",
    "/investors",
    "/investor-relations",
    "/sustainability",
    "/esg",
    "/green-finance",
    "/debt-investors",
    "/reports",
    "/en/investor-relations",
)
FOLLOW_HINTS = (
    "investor",
    "report",
    "sustainab",
    "esg",
    "green",
    "bond",
    "debt",
    "climate",
    "financ",
    "publication",
    "download",
    "nachhaltig",
)
GENERIC_LINK_TEXT = {"", "download", "pdf", "here", "read more", "view", "open"}
TIMELESS = {GREEN_BOND_FRAMEWORK, SECOND_PARTY_OPINION}  # valid until replaced, whatever year they name
YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


def _same_site(url: str, root: str) -> bool:
    host, base = urlparse(url).netloc.lower(), urlparse(root).netloc.lower().removeprefix("www.")
    return host == base or host.endswith("." + base)


def candidates(html: str, page_url: str, issuer: str, year: int) -> tuple[list[Filing], list[str]]:
    """Documents on one page, and the same-site pages worth following."""
    soup = BeautifulSoup(html, "lxml")
    docs, follow = [], []
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"]).split("#")[0]
        text = " ".join(a.get_text(" ", strip=True).split())
        label = f"{text} {urlparse(href).path.replace('-', ' ').replace('_', ' ')}"
        if href.lower().endswith(".pdf"):
            kind = kind_from_title(label)
            years = {int(y) for y in YEAR.findall(label)}
            if kind != OTHER and (kind in TIMELESS or not years or year in years):
                title = text if text.lower() not in GENERIC_LINK_TEXT else unquote(href.rsplit("/", 1)[-1])
                docs.append(Filing("crawler", issuer, title, kind, href, None, None, {"found_on": page_url}))
        elif _same_site(href, page_url) and any(h in label.lower() for h in FOLLOW_HINTS):
            follow.append(href)
    return docs, follow


class IssuerWebsite:
    name = "crawler"
    countries = ("*",)

    def __init__(self, max_pages: int = 40, delay: float = 1.0, sleep=asyncio.sleep):
        self.max_pages, self.delay, self.sleep = max_pages, delay, sleep

    async def find(self, client: httpx.AsyncClient, issuer: Issuer, year: int) -> list[Filing]:
        if not issuer.website:
            return []
        root = issuer.website.rstrip("/")
        robots = RobotFileParser()
        try:
            r = await client.get(root + "/robots.txt")
            robots.parse(r.text.splitlines() if r.status_code == 200 else [])
        except httpx.HTTPError:
            robots.parse([])
        queue = [root + p for p in SEED_PATHS]
        seen: set[str] = set()
        found: dict[str, Filing] = {}
        while queue and len(seen) < self.max_pages:
            url = queue.pop(0)
            if url in seen or not robots.can_fetch(USER_AGENT, url):
                continue
            seen.add(url)
            await self.sleep(self.delay)
            try:
                r = await client.get(url)
            except httpx.HTTPError:
                continue
            if r.status_code >= 400 or "text/html" not in r.headers.get("content-type", ""):
                continue
            docs, follow = candidates(r.text, str(r.url), issuer.name, year)
            for d in docs:
                found.setdefault(d.url, d)
            queue += [f for f in follow if f not in seen and _same_site(f, root)]
        return list(found.values())
