from __future__ import annotations

import io
import logging

import httpx

from arp import standins
from arp.core.pdf_text import page_text
from arp.ingestion.html_text import extract_html_text
from arp.net_safety import UnsafeURLError, assert_safe_fetch_target, ssrf_guard_request_hook

logger = logging.getLogger(__name__)

_MAX_CHARS = 60_000  # keep a single source's contribution to the prompt bounded


async def fetch_source_text(url: str, user_agent: str, timeout: float = 20.0, max_chars: int = _MAX_CHARS) -> str | None:
    """Best-effort fetch + text extraction for a user-selected authority
    source URL. Returns None on any failure rather than raising, so one
    unreachable source doesn't abort a multi-source derivation.
    """
    return await fetch_source_text_or_empty(url, user_agent, timeout, max_chars) or None


async def fetch_source_text_or_empty(
    url: str, user_agent: str, timeout: float = 20.0, max_chars: int = _MAX_CHARS
) -> str | None:
    """`fetch_source_text`, but "" for a page that was fetched and had no extractable text."""
    return (await fetch_source_pages(url, user_agent, timeout, max_chars))[0]


async def fetch_source_pages(
    url: str, user_agent: str, timeout: float = 20.0, max_chars: int = _MAX_CHARS
) -> tuple[str | None, list[int]]:
    """`fetch_source_text_or_empty` plus the offsets where each PDF page starts ([] for anything else)."""
    if (folder := standins.active_dir()) is not None:
        text = await standins.fetch_text(folder, url)
        return (None if text is None else text[:max_chars]), []
    try:
        assert_safe_fetch_target(url)
    except UnsafeURLError as exc:
        logger.info("Refusing to fetch authority source %s: %s", url, exc)
        return None, []
    headers = {"User-Agent": user_agent}
    try:
        async with httpx.AsyncClient(
            headers=headers, timeout=timeout, follow_redirects=True, event_hooks={"request": [ssrf_guard_request_hook]}
        ) as client:
            resp = await client.get(url)
    except (httpx.HTTPError, UnsafeURLError) as exc:
        logger.info("Failed to fetch authority source %s: %s", url, exc)
        return None, []
    if resp.status_code != 200:
        return None, []

    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    text: str | None
    breaks: list[int] = []
    if content_type == "application/pdf" or url.lower().endswith(".pdf"):
        text, breaks = extract_pdf_pages(resp.content)
    else:
        text = extract_html_text(resp.text)
    return (text or "")[:max_chars], breaks


def extract_pdf_pages(content: bytes) -> tuple[str | None, list[int]]:
    """The PDF's text with pages joined by a blank line, and the offset where each page starts."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(content))
        pages = [page_text(page) for page in reader.pages]
    except Exception as exc:  # noqa: BLE001 - malformed PDF shouldn't abort the derivation
        logger.info("Failed to parse PDF: %s", exc)
        return None, []
    breaks = [0]
    for t in pages[:-1]:
        breaks.append(breaks[-1] + len(t) + 2)
    return "\n\n".join(pages), breaks


def extract_pdf_text(content: bytes) -> str | None:
    return extract_pdf_pages(content)[0]
