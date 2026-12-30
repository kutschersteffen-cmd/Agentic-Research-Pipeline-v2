from __future__ import annotations

import asyncio
import difflib
import functools
import hashlib
import json
import logging
import re
import time
from datetime import date, timedelta
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.company_universe import ANNUAL_DOC_MAX_AGE_DAYS
from arp.ingestion.base import DocumentSource, current_filed_by
from arp.ingestion.html_text import extract_html_text
from arp.platform import sec_client
from arp.platform.storage.document_blob_store import CaptureStoreError
from arp.platform.storage.indexing_config import IndexingConfig
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.discovery import EdgarNameMatch
from arp.storage.document_store import DocumentContentStore, derive_doc_id

logger = logging.getLogger(__name__)

_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
_ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/{primary_doc}"
ARCHIVES_PREFIX = "https://www.sec.gov/Archives/"

_FORM_TO_DOCTYPE = {
    "10-K": DocType.ANNUAL_REPORT_10K,
    "DEF 14A": DocType.PROXY_DEF14A,
}

ANNUAL_FORMS = ("10-K", "20-F", "40-F")
MAX_OLDER_PAGES = 10  # of a filing list, when no date limits the search: a large bank has more than 70
FILED_BY_WINDOW_DAYS = 460  # how far before `filed_by` a fetch looks: last year's filing, not one of five years ago
_US_COUNTRIES = {"us", "usa", "united states"}

# Bump whenever ingestion/html_text.py::extract_html_text's logic changes.
# 2: full-text fallback for filings trafilatura cuts to the cover page; 3: iXBRL via parse_ixbrl; 4: footnote marks apart
_EDGAR_PARSER_LOGIC_VERSION = 4


@functools.lru_cache(maxsize=1)
def _edgar_parser_version() -> str:
    parts = [f"logic={_EDGAR_PARSER_LOGIC_VERSION}"]
    try:
        parts.append(f"trafilatura={_pkg_version('trafilatura')}")
    except PackageNotFoundError:
        parts.append("trafilatura=unknown")
    return "|".join(parts)


class SecFiling(BaseModel):
    accession: str
    form: str
    filed_at: str
    report_date: str | None
    items: str  # of an 8-K, such as `5.02,9.01`; empty for other forms
    url: str
    accepted_at: str | None = Field(default=None, exclude=True)
    primary_document: str = Field(default="", exclude=True)


class FilingSearch(BaseModel):
    filings: list[SecFiling]  # newest first
    truncated: bool  # older pages of the filing list were not read


class AnnualOriginal(BaseModel):
    accession: str
    form: str
    filing_date: str | None
    source_url: str
    primary_document: str
    content: bytes
    labels: bytes | None = None  # the filing's _lab.xml label linkbase, None when missing or failed


def _filing_key(accession: str, primary_doc: str) -> str:
    return hashlib.sha256(f"edgar:{accession}/{primary_doc}".encode()).hexdigest()


def _filings_of(page: dict, cik: str) -> list[SecFiling]:
    """The filings of one page of SEC's filing list, which holds one column per attribute."""
    forms = page.get("form", [])

    def column(name: str) -> list:
        return page.get(name) or [None] * len(forms)

    rows = zip(forms, column("accessionNumber"), column("primaryDocument"), column("filingDate"), column("reportDate"), column("items"),
               column("acceptanceDateTime"), strict=False)
    return [SecFiling(accession=accession, form=form, filed_at=filed_at or "", report_date=report_date or None, items=items or "", accepted_at=accepted_at,
                   primary_document=primary, url=_ARCHIVES_BASE.format(cik_int=int(cik), accession_nodash=accession.replace("-", ""), primary_doc=primary))
            for form, accession, primary, filed_at, report_date, items, accepted_at in rows]


def _older_pages(submissions: dict, filed_from: str | None, filed_to: str | None) -> list[str]:
    """The names of the older pages of a filing list that can hold filings of these days, newest first."""
    pages = sorted(submissions.get("filings", {}).get("files") or [], key=lambda p: p["filingTo"], reverse=True)
    return [p["name"] for p in pages if (not filed_from or p["filingTo"] >= filed_from) and (not filed_to or p["filingFrom"] <= filed_to)]


def _filed(d: SourceDocument, fallback: str) -> str:
    """The day a filing was filed; a filing read from the store has no date, its title ends with the period."""
    in_title = re.search(r"(\d{4}-\d\d-\d\d)\)$", d.title)
    return (d.published_at or (in_title[1] if in_title else fallback))[:10]


def _is_stale(d: SourceDocument, oldest: str) -> bool:
    return (d.source_url or "").startswith(ARCHIVES_PREFIX) and _filed(d, oldest) < oldest


def _oldest_day() -> str:
    return (date.today() - timedelta(days=ANNUAL_DOC_MAX_AGE_DAYS)).isoformat()


def without_stale_filings(documents: list[SourceDocument]) -> list[SourceDocument]:
    """Drops an SEC filing too old to say what the company does today. A company that left the SEC still has its last one
    there (Advantest: 2015); without it the company counts as not read, not as "none"."""
    oldest = _oldest_day()
    return [d for d in documents if not _is_stale(d, oldest)]


def without_later_documents(documents: list[SourceDocument], cut_off: str | None) -> list[SourceDocument]:
    """Drops the documents published after `cut_off` (an ISO date; the day itself counts). A document without a date counts."""
    return documents if not cut_off else [d for d in documents if not d.published_at or d.published_at[:10] <= cut_off]


def newest_document(documents: list[SourceDocument]) -> SourceDocument | None:
    """The newest of these documents, by the day `without_stale_filings` goes by; none if there is none."""
    oldest = _oldest_day()
    return max(documents, key=lambda d: _filed(d, oldest), default=None)


def newest_stale_filing(documents: list[SourceDocument]) -> SourceDocument | None:
    """The newest of the filings `without_stale_filings` drops, by the same date; none if it keeps all."""
    oldest = _oldest_day()
    return max((d for d in documents if _is_stale(d, oldest)), key=lambda d: _filed(d, oldest), default=None)


class EdgarDocumentSource(DocumentSource):
    """Fetches US filings (10-K, DEF 14A) from SEC EDGAR's free, no-key APIs.

    Requests go through `SecClient` (contact, rate limit, retries). EDGAR has no
    sustainability-report or earnings-transcript endpoint, so those doc
    types come from LocalFileDocumentSource (manual upload or the
    discovery crawler) instead.
    """

    name = "edgar"

    def __init__(
        self,
        user_agent: str,
        cache_dir: Path,
        content_store: DocumentContentStore | None = None,
        submissions_ttl_hours: float = 24.0,
        indexing_config: IndexingConfig | None = None,
    ) -> None:
        self.sec = sec_client.SecClient(user_agent)
        self._cache_dir = cache_dir
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._ticker_map: dict[str, str] | None = None
        self._name_index: list[EdgarNameMatch] | None = None
        self._lock = asyncio.Lock()
        self._content_store = content_store
        self._submissions_ttl_hours = submissions_ttl_hours
        self._indexing_config = indexing_config

    async def fetch(
        self, company: CompanyRef, doc_types: list[DocType] | None = None, filed_by: str | None = None, strict: bool = False
    ) -> list[SourceDocument]:
        """`filed_by` (an ISO date) skips filings after it, so the newest one on or before that day comes back. `strict`: a
        filing that is listed but whose download fails raises (httpx.HTTPError) instead of being left out, so a caller can
        tell "no such filing" from "not loaded"."""
        filed_by = filed_by or current_filed_by()
        error: Exception | None = None
        try:
            live = await self._fetch_live(company, doc_types, filed_by, strict)
        except (httpx.HTTPError, ValueError) as exc:  # unreachable, or a proxy's block page where JSON should be
            live, error = None, exc
        if live is not None:
            return live
        stored = self._stored_filings(company, doc_types, filed_by)  # SEC gave no answer: read what an earlier fetch stored
        if stored:
            logger.warning("SEC EDGAR gave no answer for %s (%s); using %d stored filing(s)", company.company_id,
                           f"{type(error).__name__}: {error}" if error else "no submissions", len(stored))
        elif error is not None:
            raise error
        return stored

    def _stored_filings(
        self, company: CompanyRef, doc_types: list[DocType] | None, filed_by: str | None = None
    ) -> list[SourceDocument]:
        """The newest registered SEC filing per form whose parsed text is still in the content store, also a text an
        older parser version made: SEC gives no answer here, so there is nothing to parse again."""
        if self._content_store is None:
            return []
        wanted = {dt.value for dt in _FORM_TO_DOCTYPE.values() if not doc_types or dt in doc_types}
        parsed_by_key = {}
        for ref in sorted(self._content_store.list_all_documents(), key=lambda r: r.last_seen_at or ""):
            if ref.company_id == company.company_id and ref.doc_type in wanted and (ref.source_url or "").startswith(ARCHIVES_PREFIX):
                if filed_by and (ref.published_at or "")[:10] > filed_by:
                    continue
                version, parsed = self._content_store.latest(ref.content_key) or ("", None)
                if parsed is not None and parsed.full_text.strip():
                    parsed_by_key[ref.doc_type] = (ref, version, parsed)  # the last one with text per form wins
        return [
            SourceDocument(
                doc_id=ref.doc_id, company_id=company.company_id, doc_type=DocType(ref.doc_type), title=ref.title,
                source_url=ref.source_url, published_at=ref.published_at, full_text=parsed.full_text,
                sha256=parsed.text_sha256, language="en", decimal="point", content_key=ref.content_key,
                parser_version=version)
            for ref, version, parsed in parsed_by_key.values()
        ]

    async def _fetch_live(
        self, company: CompanyRef, doc_types: list[DocType] | None = None, filed_by: str | None = None, strict: bool = False
    ) -> list[SourceDocument] | None:
        """None when SEC has no submissions to give (a 404, which a blocking proxy also answers)."""
        wanted_forms = [f for f, dt in _FORM_TO_DOCTYPE.items() if not doc_types or dt in doc_types]
        if not wanted_forms:
            return []
        if self._content_store is not None:
            try:
                safe_id(company.company_id, label="company_id")
            except UnsafeIdentifierError:
                # Mirrors LocalFileDocumentSource.fetch: fail this one
                # company closed rather than let a malformed company_id
                # reach register_document, and don't abort the batch.
                logger.warning("Rejected unsafe company_id in EDGAR fetch: %r", company.company_id)
                return []
        cik = company.cik
        if not cik and (not company.country or company.country.strip().lower() in _US_COUNTRIES):
            cik = await self._resolve_cik(company.ticker)
        if not cik:
            logger.info("EDGAR: could not resolve CIK for %s, skipping", company.company_id)
            return []

        async with httpx.AsyncClient(headers=self.sec.headers, timeout=60.0) as client:
            submissions = await self._get_submissions(client, cik.zfill(10))
            if not submissions:
                return None
            docs: list[SourceDocument] = []
            failure: httpx.HTTPError | None = None
            for form in wanted_forms:
                filing = await self._newest_filing(client, submissions, cik, ANNUAL_FORMS if form == "10-K" else (form,), filed_by)
                if filing is None:
                    continue
                accession = filing.accession.replace("-", "")
                try:
                    text, content_key, raw_bytes = await self._get_filing_text(client, filing.url, accession, filing.primary_document)
                    failed = httpx.HTTPError(f"The {filing.form} filed {filing.filed_at or None} is listed but could not be loaded")
                except (sec_client.SecRefused, sec_client.SecUnavailable) as exc:
                    text, content_key, raw_bytes = None, _filing_key(accession, filing.primary_document), None
                    failed = failure = exc
                if text and text.strip():
                    doc = await self._document(client, company, _FORM_TO_DOCTYPE[form], filing, (text, content_key, raw_bytes))
                    docs += [doc] if doc else []
                elif strict:
                    raise failed
                else:  # the text an older parser version made is better than no filing
                    docs += [d for d in self._stored_filings(company, [_FORM_TO_DOCTYPE[form]], filed_by) if d.content_key == content_key]
            if failure and not docs:
                raise failure
            return docs

    async def _document(
        self, client: httpx.AsyncClient, company: CompanyRef, doc_type: DocType, filing: SecFiling, loaded: tuple[str, str | None, bytes | None]
    ) -> SourceDocument | None:
        """The loaded filing (text, content key, original bytes) as a registered document; None when its original could not be archived."""
        text, content_key, raw_bytes = loaded
        # The period of report names the year (Argus step 2 reads it from the title); else the filing date.
        title = f"{company.name} {filing.form} ({f'period {filing.report_date}' if filing.report_date else filing.filed_at or None})"
        kwargs: dict = dict(
            company_id=company.company_id,
            doc_type=doc_type,
            title=title,
            source_url=filing.url,
            fiscal_period=filing.filed_at or None,
            published_at=filing.accepted_at,
            full_text=text,
            sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            language="en",
            decimal="point",  # US filings: "383,285" is a thousands group
        )
        if self._content_store is None or content_key is None:
            return SourceDocument(**kwargs)
        kwargs["content_key"] = content_key
        kwargs["parser_version"] = _edgar_parser_version()
        kwargs["doc_id"] = self._content_store.register_document(
            doc_id=derive_doc_id(company.company_id, doc_type.value, content_key),
            company_id=company.company_id,
            doc_type=doc_type.value,
            content_key=content_key,
            title=title,
            local_path=None,
            source_url=filing.url,
        )
        if self._indexing_config is not None:
            try:
                if raw_bytes is None and not self._has_stored_blob(content_key):
                    # Parse-cache hit, but an earlier store attempt failed: fetch and archive again.
                    _, raw_bytes = await self._get_and_extract_text(client, filing.url)
                self._index_and_archive(
                    kwargs["doc_id"], company.company_id, doc_type, title, content_key, text, raw_bytes, filing.url, filing.filed_at or None
                )
            except (CaptureStoreError, httpx.HTTPError) as exc:
                # Not collected: no verified copy of the original bytes.
                logger.warning("EDGAR filing %s not collected: %s", filing.url, exc)
                return None
        return SourceDocument(**kwargs)

    async def _newest_filing(
        self, client: httpx.AsyncClient, submissions: dict, cik: str, forms: tuple[str, ...], filed_by: str | None
    ) -> SecFiling | None:
        """The newest filing of these forms filed by that day. Without `filed_by` only the newest page of the filing list is read; with it,
        the older pages of the FILED_BY_WINDOW_DAYS before it too."""

        def newest(page: dict) -> SecFiling | None:
            return next((f for f in _filings_of(page, cik) if f.form in forms and (not filed_by or f.filed_at <= filed_by)), None)

        found = newest(submissions.get("filings", {}).get("recent", {}))
        if found or not filed_by:
            return found
        since = (date.fromisoformat(filed_by) - timedelta(days=FILED_BY_WINDOW_DAYS)).isoformat()
        for name in _older_pages(submissions, since, filed_by):
            if found := newest(await self._get_older_page(client, name)):
                return found
        return None

    def _has_stored_blob(self, content_key: str) -> bool:
        """The registry names a stored copy AND the blob store still has it (a lost blob is re-archived)."""
        from arp.platform.storage.document_blob_store import blob_store_for

        ref = self._content_store.list_documents_by_content_keys([content_key]).get(content_key)
        if not (ref and ref.storage_uri):
            return False
        # The blob key is the sha256 of the bytes, the last segment of file://... or s3://bucket/<sha>.
        return blob_store_for(self._indexing_config).exists(ref.storage_uri.rsplit("/", 1)[-1])

    def _index_and_archive(
        self,
        doc_id: str,
        company_id: str,
        doc_type: DocType,
        title: str,
        content_key: str,
        full_text: str,
        raw_bytes: bytes | None,
        source_url: str,
        fiscal_period: str | None = None,
    ) -> None:
        """Object-store archival, mirrors LocalFileDocumentSource._index_and_archive.
        raw_bytes is None on a parsed-content cache hit (see _get_filing_text) --
        there's nothing new to archive since the original bytes were already
        archived (or attempted) the first time this filing was registered."""
        if raw_bytes is not None:
            from arp.platform.storage.document_blob_store import blob_store_for, upload_or_fail

            # Blob key is the sha256 of the bytes; this source's content_key hashes the accession instead.
            storage_uri = upload_or_fail(blob_store_for(self._indexing_config), hashlib.sha256(raw_bytes).hexdigest(), raw_bytes)
            if self._content_store is not None:
                self._content_store.set_storage_uri(doc_id, storage_uri)

    async def fetch_latest_annual_original(
        self, cik: str, *, client: httpx.AsyncClient | None = None, labels: bool = False
    ) -> AnnualOriginal | None:
        """The first 10-K, 20-F or 40-F (no amendments) in the recent filings, as the original bytes; None if there is none."""
        if client is None:
            async with httpx.AsyncClient(headers=self.sec.headers, timeout=60.0) as own:
                return await self.fetch_latest_annual_original(cik, client=own, labels=labels)
        cik10 = cik.zfill(10)
        recent = ((await self._get_submissions(client, cik10)) or {}).get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        idx = next((i for i, f in enumerate(forms) if f in ANNUAL_FORMS), None)
        if idx is None:
            return None
        accession = recent["accessionNumber"][idx]
        primary = recent["primaryDocument"][idx]
        url = _ARCHIVES_BASE.format(cik_int=int(cik10), accession_nodash=accession.replace("-", ""), primary_doc=primary)
        resp = await self.sec.get(url, client=client)
        resp.raise_for_status()
        return AnnualOriginal(
            accession=accession, form=forms[idx], filing_date=recent.get("filingDate", [None] * len(forms))[idx],
            source_url=url, primary_document=primary, content=resp.content,
            labels=await self._fetch_labels(client, url.rpartition("/")[0]) if labels else None,
        )

    async def _fetch_labels(self, client: httpx.AsyncClient, folder: str) -> bytes | None:
        """The first _lab.xml listed in the filing folder's index.json; None (logged) on any failure."""
        try:
            resp = await self.sec.get(f"{folder}/index.json", client=client)
            resp.raise_for_status()
            items = resp.json()["directory"]["item"]
            name = next((i["name"] for i in items if i["name"].endswith("_lab.xml")), None)
            if name is None:
                logger.info("no label file in %s", folder)
                return None
            resp = await self.sec.get(f"{folder}/{name}", client=client)
            resp.raise_for_status()
            return resp.content
        except Exception as exc:  # noqa: BLE001 -- a label problem never fails the annual report
            logger.warning("label file in %s not fetched: %s", folder, exc)
            return None

    async def _get_submissions(self, client: httpx.AsyncClient, cik10: str) -> dict | None:
        return await self._get_filing_list(client, f"CIK{cik10}.json", self._cache_dir / f"submissions_{cik10}.json")

    async def _get_older_page(self, client: httpx.AsyncClient, name: str) -> dict:
        return await self._get_filing_list(client, name, self._cache_dir / name) or {}

    async def _get_filing_list(self, client: httpx.AsyncClient, name: str, path: Path) -> dict | None:
        """Filings change over time, so this is TTL-bounded (unlike the
        accession-keyed filing-document cache below, which never
        expires) -- a plain JSON file next to the ticker map, not the
        content store, since submissions payloads aren't parsed document
        text and don't belong in the parsed_content schema."""
        if path.exists() and sec_client.cache_allowed():
            try:
                payload = json.loads(path.read_text())
                if time.time() - payload["_fetched_at"] < self._submissions_ttl_hours * 3600:
                    return payload["data"]
            except (json.JSONDecodeError, KeyError, OSError):
                pass  # corrupt/stale cache entry -- treat as a miss

        data = await self._get_json(client, _SUBMISSIONS_URL.format(name=name))
        if data is not None and sec_client.cache_allowed():
            try:
                path.write_text(json.dumps({"_fetched_at": time.time(), "data": data}))
            except OSError:
                logger.warning("Could not write the EDGAR filing list %s", path.name)
        return data

    async def _get_filing_text(
        self, client: httpx.AsyncClient, url: str, accession: str, primary_doc: str
    ) -> tuple[str | None, str | None, bytes | None]:
        """Filing documents are immutable once filed (an accession number
        is never reused), so this cache -- unlike submissions -- has no
        TTL and is the strongest cache key in the system. Reuses
        DocumentContentStore's parsed_content table (key_kind=
        "edgar_accession") rather than a separate cache, so `arp
        documents cache-stats`/`cache-prune` cover EDGAR content too.
        Returns (text, content_key, raw_bytes); content_key is None when no
        content_store is configured, matching LocalFileDocumentSource's
        doc_id=None-on-no-store convention. raw_bytes is only populated on
        a fresh fetch (None on a parsed-content cache hit) -- the live
        object-store archival hook only ever needs it once, at first
        registration; a re-run against a cache hit is a content-cache read,
        not a re-registration.
        """
        if self._content_store is None:
            text, raw_bytes = await self._get_and_extract_text(client, url)
            return text, None, raw_bytes

        content_key = _filing_key(accession, primary_doc)
        cached = self._content_store.lookup(content_key, _edgar_parser_version())
        if cached is not None:
            return cached.full_text, content_key, None

        text, raw_bytes = await self._get_and_extract_text(client, url)
        if text and text.strip():
            self._content_store.store(
                content_key,
                key_kind="edgar_accession",
                parser_version=_edgar_parser_version(),
                source_suffix=Path(primary_doc).suffix.lower(),
                byte_size=len(text.encode("utf-8")),
                text=text,
                page_breaks=[],
            )
        return text, content_key, raw_bytes

    async def list_filings(self, cik: str, forms: tuple[str, ...]) -> list[dict]:
        """The filings of these forms on the newest page of the company's filing list, newest first. Raises httpx.HTTPError when SEC cannot be
        reached; an empty list when it knows no filings."""
        return [f.model_dump() for f in (await self.search_filings(cik, forms)).filings]

    async def search_filings(
        self, cik: str, forms: tuple[str, ...] = (), *, filed_from: str | None = None, filed_to: str | None = None,
        items: tuple[str, ...] = (), limit: int | None = None,
    ) -> FilingSearch:
        """The filings with one of these forms (exactly: `10-K` leaves out `10-K/A`) and 8-K items, filed in these days, newest first. Older
        pages of the filing list are read only for `filed_from` or `limit`; without `filed_from` at most MAX_OLDER_PAGES of them."""

        def matching(page: dict) -> list[SecFiling]:
            return [f for f in _filings_of(page, cik)
                    if (not forms or f.form in forms) and (not items or set(items) & set(f.items.split(",")))
                    and (not filed_from or f.filed_at >= filed_from) and (not filed_to or f.filed_at <= filed_to)]

        truncated = False
        async with httpx.AsyncClient(headers=self.sec.headers, timeout=60.0) as client:
            submissions = await self._get_submissions(client, cik.zfill(10)) or {}
            found = matching(submissions.get("filings", {}).get("recent", {}))
            older = _older_pages(submissions, filed_from, filed_to) if filed_from or limit else []
            for read, name in enumerate(older):
                if limit and len(found) >= limit:
                    break
                if not filed_from and read == MAX_OLDER_PAGES:
                    truncated = True
                    break
                found += matching(await self._get_older_page(client, name))
        found.sort(key=lambda f: (f.filed_at, f.accession), reverse=True)
        return FilingSearch(filings=found[:limit], truncated=truncated)

    async def fetch_html(self, url: str) -> str:
        """The filing document as it is filed, tags included (the text a fetch keeps has none). Raises httpx.HTTPError."""
        resp = await self.sec.get(url)
        resp.raise_for_status()
        return resp.text

    async def resolve_cik(self, ticker: str | None) -> str | None:
        """Public wrapper over the same CIK resolution `fetch` uses
        internally -- for callers (e.g. XbrlFactSource) that need a CIK
        without fetching filing text through this source."""
        return await self._resolve_cik(ticker)

    async def _resolve_cik(self, ticker: str | None) -> str | None:
        if not ticker:
            return None
        async with self._lock:
            if self._ticker_map is None:
                self._ticker_map = await self._load_ticker_map()
        return self._ticker_map.get(ticker.upper())

    async def _load_ticker_map(self) -> dict[str, str]:
        cache_path = self._cache_dir / "sec_company_tickers.json"
        if cache_path.exists() and sec_client.cache_allowed():
            try:
                raw = json.loads(cache_path.read_text())
                return {row["ticker"].upper(): str(row["cik_str"]) for row in raw.values()}
            except (json.JSONDecodeError, KeyError, OSError):
                pass
        async with httpx.AsyncClient(headers=self.sec.headers, timeout=60.0) as client:
            resp = await self.sec.get(_TICKER_MAP_URL, client=client)
            resp.raise_for_status()
            raw = resp.json()
        if sec_client.cache_allowed():
            cache_path.write_text(json.dumps(raw))
        return {row["ticker"].upper(): str(row["cik_str"]) for row in raw.values()}

    async def _load_name_index(self) -> list[EdgarNameMatch]:
        """Company-name-indexed view of the same ticker/CIK/title map
        _load_ticker_map uses (same on-disk cache file,
        sec_company_tickers.json) -- built lazily, only when
        search_by_name is actually called, so ordinary document fetching
        never pays for it."""
        cache_path = self._cache_dir / "sec_company_tickers.json"
        if cache_path.exists() and sec_client.cache_allowed():
            try:
                raw = json.loads(cache_path.read_text())
                return [
                    EdgarNameMatch(ticker=row["ticker"], cik=str(row["cik_str"]), title=row["title"])
                    for row in raw.values()
                ]
            except (json.JSONDecodeError, KeyError, OSError):
                pass
        async with httpx.AsyncClient(headers=self.sec.headers, timeout=60.0) as client:
            resp = await self.sec.get(_TICKER_MAP_URL, client=client)
            resp.raise_for_status()
            raw = resp.json()
        if sec_client.cache_allowed():
            cache_path.write_text(json.dumps(raw))
        return [EdgarNameMatch(ticker=row["ticker"], cik=str(row["cik_str"]), title=row["title"]) for row in raw.values()]

    async def search_by_name(self, name: str, limit: int = 5) -> list[EdgarNameMatch]:
        """Fuzzy/substring match against SEC's own company-title map --
        unlike _resolve_cik (which requires an exact ticker), this lets a
        bare company name with no known ticker/cik find candidate EDGAR
        filers. Deterministic, no LLM: this is one of the real signals the
        identity-resolution challenge/adjudicate agents (see
        arp/discovery/identity_agents.py) reason over, never a final
        answer accepted on its own -- multiple equally plausible matches
        (a real risk: common names, multiple listings) are returned as-is
        rather than picked for the caller, precisely so the challenge step
        can flag that ambiguity instead of it being silently resolved here.
        """
        async with self._lock:
            if self._name_index is None:
                self._name_index = await self._load_name_index()
        lowered = name.strip().lower()
        if not lowered:
            return []
        exact = [m for m in self._name_index if m.title.lower() == lowered]
        if exact:
            return exact[:limit]
        substring = [m for m in self._name_index if lowered in m.title.lower()]
        if substring:
            return substring[:limit]
        by_title = {m.title: m for m in self._name_index}
        close_titles = difflib.get_close_matches(name, list(by_title.keys()), n=limit, cutoff=0.75)
        return [by_title[t] for t in close_titles]

    async def _get_json(self, client: httpx.AsyncClient, url: str) -> dict | None:
        resp = await self.sec.get(url, client=client)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    async def _get_and_extract_text(self, client: httpx.AsyncClient, url: str) -> tuple[str | None, bytes | None]:
        """Returns (extracted_text, raw_bytes) -- raw_bytes is the exact
        response body as fetched, kept alongside the extracted text so a
        caller can archive the true original (see IndexingConfig/
        upload_document_if_enabled) without a second HTTP round-trip."""
        resp = await self.sec.get(url, client=client)
        if resp.status_code != 200:
            return None, None
        raw_bytes = resp.content
        if url.lower().endswith((".htm", ".html")):
            return extract_html_text(resp.text), raw_bytes
        return resp.text, raw_bytes

