from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx

from arp.core.jsonl_io import append_jsonl
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.discovery.crawler import CandidateDocumentLink
from arp.discovery.doc_check import check_document
from arp.net_safety import UnsafeURLError, ssrf_guard_request_hook
from arp.platform.storage.document_blob_store import CaptureStoreError, upload_or_fail
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.discovery import CaptureRecord, DiscoveredDocument
from arp.storage.capture_log import CAPTURE_LOG, latest_capture  # noqa: F401
from arp.storage.locks import KeyedLock

logger = logging.getLogger(__name__)

_capture_locks = KeyedLock(lock_path=lambda log: Path(log + ".lock"))


def append_capture(documents_dir: Path, record: CaptureRecord) -> None:
    log = documents_dir / CAPTURE_LOG
    with _capture_locks.acquire(str(log)):
        append_jsonl(log, record.model_dump())

_EXT_BY_CONTENT_TYPE = {
    "application/pdf": ".pdf",
    "text/html": ".html",
    "text/plain": ".txt",
    "application/xhtml+xml": ".xhtml",
    "application/zip": ".zip",
    "application/x-zip-compressed": ".zip",
}


class DownloadTooLarge(Exception):
    pass


async def _get_capped(client: httpx.AsyncClient, url: str, headers: dict, max_bytes: int) -> tuple[httpx.Response, bytes]:
    """GET `url`, reading at most `max_bytes` of the body. The returned response is closed (status, headers,
    history and url are still readable); an error status gets no body read."""
    async with client.stream("GET", url, headers=headers) as resp:
        if not resp.is_success:
            return resp, b""
        try:
            declared = int(resp.headers.get("content-length", ""))
        except ValueError:
            declared = 0
        if declared > max_bytes:
            raise DownloadTooLarge(f"larger than {max_bytes} bytes")
        body = bytearray()
        async for chunk in resp.aiter_bytes():
            body += chunk
            if len(body) > max_bytes:
                raise DownloadTooLarge(f"larger than {max_bytes} bytes")
        return resp, bytes(body)


def _still_stored(prior: DiscoveredDocument, store) -> bool:
    """The known document's blob and working copy both still exist; a store error counts as missing."""
    try:
        return bool(prior.sha256 and prior.local_path and store.exists(prior.sha256) and Path(prior.local_path).exists())
    except Exception as exc:  # noqa: BLE001 - a failed check means a full download, never a failed company
        logger.warning("Could not check the stored copy of %s: %s", prior.url, exc)
        return False


def _slugify(text: str, max_len: int = 80) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", text).strip("-")
    return slug[:max_len] or "document"


async def download_documents(
    company: CompanyRef,
    candidates: list[CandidateDocumentLink],
    documents_dir: Path,
    user_agent: str,
    timeout_seconds: float = 30.0,
    *,
    store,
    trigger: str = "discovery",
    rights_tag: str = "public_disclosure",
    transport: httpx.AsyncBaseTransport | None = None,
    known: dict[str, DiscoveredDocument] | None = None,
    max_bytes: int = 200_000_000,
    check_hosts: bool = True,
) -> list[DiscoveredDocument]:
    """Downloads each candidate link into
    `documents_dir/<company_id>/<doc_type>/<slug>` and returns the resulting
    DiscoveredDocument records (content hash included), so callers can diff
    against previously known state. The bytes go to `store` and are read
    back and hash-checked first; a document whose copy cannot be verified is
    logged as uncollected, gets no working copy and is skipped.

    A URL in `known` (the change detector's manifest) is fetched with its stored
    ETag / Last-Modified; on `304` the stored entry is reused when its blob and
    working copy are still there, else the URL is fetched again in full.

    A body over `max_bytes` is refused while it streams: the candidate is skipped like a failed download
    (no blob, no working copy, no capture record).

    `check_hosts=False` leaves out the SSRF check of each request's host: only for answers that come from test stand-ins.
    """
    discovered: list[DiscoveredDocument] = []
    rejected_shas = {d.sha256 for d in (known or {}).values() if d.review == "rejected" and d.sha256}
    try:
        safe_company_id = safe_id(company.company_id, label="company_id")
    except UnsafeIdentifierError:
        logger.warning("Rejected unsafe company_id in document download: %r", company.company_id)
        return discovered
    headers = {"User-Agent": user_agent}
    async with httpx.AsyncClient(
        headers=headers,
        timeout=timeout_seconds,
        follow_redirects=True,
        event_hooks={"request": [ssrf_guard_request_hook] if check_hosts else []},
        transport=transport,
    ) as client:
        for candidate in candidates:
            prior = (known or {}).get(candidate.url)
            if prior and prior.review == "rejected":
                continue  # a reviewer dropped this URL: no request
            conditional = {}
            if prior and prior.http_etag:
                conditional["If-None-Match"] = prior.http_etag
            if prior and prior.http_last_modified:
                conditional["If-Modified-Since"] = prior.http_last_modified
            try:
                resp, content = await _get_capped(client, candidate.url, conditional, max_bytes)
                if resp.status_code == 304:
                    if prior is None:
                        logger.info("Skipping %s: 304 to a request without conditional headers", candidate.url)
                        continue
                    if prior.sha256 in rejected_shas:
                        continue  # the bytes a reviewer dropped, held at another URL
                    if _still_stored(prior, store):
                        record = CaptureRecord(
                            trigger=trigger,
                            url_chain=[candidate.url],
                            status=304,
                            headers={k: v for k, v in resp.headers.items() if k.lower() != "set-cookie"},
                            content_key=prior.sha256,
                            storage_uri=store.uri(prior.sha256),
                            rights_tag=rights_tag,
                            collected=True,
                        )
                        append_capture(documents_dir, record)
                        discovered.append(
                            prior.model_copy(update={"capture_id": record.capture_id, "discovered_at": now_iso(), "alias_of": None})
                        )
                        continue
                    resp, content = await _get_capped(client, candidate.url, {}, max_bytes)  # stored copy gone: fetch it in full
                resp.raise_for_status()
            except (httpx.HTTPError, UnsafeURLError, DownloadTooLarge) as exc:
                logger.info("Failed to download %s: %s", candidate.url, exc)
                continue

            content_key = hashlib.sha256(content).hexdigest()
            record = CaptureRecord(
                trigger=trigger,
                url_chain=[str(r.url) for r in resp.history] + [str(resp.url)],
                status=resp.status_code,
                headers={k: v for k, v in resp.headers.items() if k.lower() != "set-cookie"},
                content_key=content_key,
                storage_uri=None,
                rights_tag=rights_tag,
            )
            try:
                record.storage_uri = upload_or_fail(store, content_key, content)
            except CaptureStoreError as exc:
                logger.warning("Capture store failed for %s: %s", candidate.url, exc)
                record.error = str(exc)
                append_capture(documents_dir, record)
                continue
            record.collected = True
            append_capture(documents_dir, record)
            if content_key in rejected_shas:
                continue  # the bytes a reviewer dropped, at another URL: captured, not kept

            content_type = resp.headers.get("content-type", "").split(";")[0].strip()
            url_ext = Path(urlparse(candidate.url).path).suffix.lower()
            ext = ".zip" if url_ext == ".xbri" else _EXT_BY_CONTENT_TYPE.get(content_type)  # .xbri: an ESEF package is a ZIP
            if content.startswith(b"%PDF-"):
                ext = ".pdf"  # a download script's address says nothing about the file
            if ext is None:
                ext = url_ext if url_ext in (".pdf", ".html", ".htm", ".txt", ".xhtml", ".zip") else ".html"

            dest_dir = documents_dir / safe_company_id / candidate.doc_type.value
            dest_dir.mkdir(parents=True, exist_ok=True)
            filename = _slugify(candidate.link_text or Path(urlparse(candidate.url).path).stem) + ext
            dest_path = dest_dir / filename
            dest_path.write_bytes(content)
            check = await asyncio.to_thread(check_document, dest_path, company) if ext == ".pdf" else None

            discovered.append(
                DiscoveredDocument(
                    company_id=company.company_id,
                    doc_type=candidate.doc_type,
                    url=candidate.url,
                    local_path=str(dest_path),
                    sha256=content_key,
                    http_last_modified=resp.headers.get("last-modified"),
                    http_etag=resp.headers.get("etag"),
                    capture_id=record.capture_id,
                    **(check._asdict() if check else {}),
                )
            )
    return discovered
