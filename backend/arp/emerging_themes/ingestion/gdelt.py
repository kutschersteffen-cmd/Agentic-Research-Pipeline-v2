from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from arp.emerging_themes.ingestion.base import MentionSource, get_with_retries
from arp.schemas.emerging_themes import MentionSourceType, RawMention

logger = logging.getLogger(__name__)

_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

# Broad global-news query terms -- see edgar_fts.py's _DEFAULT_QUERY_TERMS
# docstring for why these are generic rather than thematic, and the same
# Phase 2 note about closing the loop with the Detect layer's own terms.
_DEFAULT_QUERY_TERMS = [
    "emerging technology investment",
    "supply chain shift",
    "new regulation industry",
    "market disruption",
]


def _quoted(term: str) -> str:
    return f'"{term}"' if " " in term or "-" in term else term


def group_query(terms: list[str]) -> str | None:
    """One OR query for a group of terms, or None when nothing is left: GDELT rejects terms under 3 characters, wants
    phrases and hyphenated terms in quotes and OR blocks in parentheses."""
    parts = [_quoted(t) for t in terms if len(t) >= 3]
    if len(parts) < 2:
        return parts[0] if parts else None
    return f"({' OR '.join(parts)})"


class GdeltSource(MentionSource):
    """GDELT DOC 2.0 API -- free, no key, real-time global news coverage
    with tone/entity tagging. The source plan's primary volume/velocity
    signal.

    Known limitation, documented rather than silently worked around: the
    DOC 2.0 `artlist` mode returns article metadata (title, url, domain,
    seendate) but not body text or even a snippet, so `RawMention.text`
    here is the headline alone -- thinner material for the Extract layer
    to ground a claim/quote against than a real snippet. `seendate` is
    closer to crawl time than true publication time, same caveat as any
    web-crawled feed.
    """

    name = "gdelt"

    def __init__(
        self,
        query_terms: list[str | list[str]] | None = None,
        max_records: int = 75,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._query_terms = query_terms or _DEFAULT_QUERY_TERMS
        self._max_records = max_records
        self._transport = transport

    async def fetch(self, since: datetime) -> list[RawMention]:
        self.failed_requests = 0
        mentions: list[RawMention] = []
        start = since.strftime("%Y%m%d%H%M%S")
        end = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        async with httpx.AsyncClient(timeout=30.0, transport=self._transport) as client:
            for term in self._query_terms:
                query = term if isinstance(term, str) else group_query(term)
                if query is None:
                    continue
                params = {
                    "query": query,
                    "mode": "artlist",
                    "format": "json",
                    "maxrecords": str(self._max_records),
                    "sort": "hybridrel",
                    "startdatetime": start,
                    "enddatetime": end,
                }
                try:
                    resp = await get_with_retries(client, _DOC_URL, params=params)
                    payload = resp.json()
                except (httpx.HTTPError, ValueError) as exc:
                    self.failed_requests += 1
                    logger.warning("GDELT query failed for %r: %s", query, exc)
                    continue
                mentions.extend(self._parse_articles(payload))
        return mentions

    @staticmethod
    def _parse_articles(payload: dict) -> list[RawMention]:
        articles = payload.get("articles", [])
        mentions: list[RawMention] = []
        for article in articles:
            title = article.get("title", "").strip()
            url = article.get("url", "")
            if not title or not url:
                continue
            mentions.append(
                RawMention(
                    source_type=MentionSourceType.GDELT,
                    title=title,
                    text=title,
                    url=url,
                    published_at=None,  # seendate is crawl time, not true publish time -- see class docstring
                    published_at_is_estimated=True,
                )
            )
        return mentions
