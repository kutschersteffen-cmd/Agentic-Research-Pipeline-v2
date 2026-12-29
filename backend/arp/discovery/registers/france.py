"""France: the AMF's register of regulated information (info-financiere.gouv.fr), asked by ISIN. Slice 1 of spec
national-filing-registers."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlparse

import arp.discovery.registers.notes as notes
from arp.db.doc_identity import reporting_year
from arp.discovery.crawler import CandidateDocumentLink
from arp.discovery.registers.client import RegisterSession
from arp.discovery.registers.result import RegisterResult
from arp.ingestion.esef import parse_file
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.discovery import DiscoveredDocument

logger = logging.getLogger(__name__)

REGISTER = "fr"
LIST_URL = "https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records"
CHECK_URL = LIST_URL + "?limit=1"
REGISTRATION_DOCUMENT = "Registration document"
ANNUAL_FINANCIAL_REPORT = "Annual financial and audit reports"
_PACKAGE_SUFFIXES = (".zip", ".xbri", ".xhtml")
_NOT_AN_ANNUAL_REPORT = ("résultats", "results", "communiqué", "press release", "pilier 3", "pillar 3", "20-f")
_NOT_A_REPORT_PDF = (*_NOT_AN_ANNUAL_REPORT, "mise à disposition", "availability", "modalités")
_CURRENT_DAYS = 548  # the limit ESEF uses for a current annual report
_LATE_DAYS = 180  # an annual financial report this much after the registration document is the newer annual report
_MAX_TRIES = 3
_UNSAFE = re.compile(r"[^a-zA-Z0-9._-]+")  # what the downloader turns into "-" in a file name


@dataclass(frozen=True)
class Filing:
    day: date
    title: str
    kind: str
    url: str

    @property
    def suffix(self) -> str:
        return Path(urlparse(self.url).path).suffix.lower()


def file_title(filing: Filing) -> str:
    """The file's name: the title and the register's file number, which keeps files of one title apart (a broken one is deleted,
    a good one must stay). The number has no year, so the title's year stays the file's year; both fit the 80 characters kept."""
    number = _UNSAFE.sub("-", Path(urlparse(filing.url).path).stem)[-30:]
    return f"{_UNSAFE.sub('-', filing.title).strip('-')[:79 - len(number)]}-{number}"


def list_url(isin: str) -> str:
    where = f'identificationsociete_iso_cd_isi="{isin}" and subtype_of_information in ("{REGISTRATION_DOCUMENT}","{ANNUAL_FINANCIAL_REPORT}")'
    return f"{LIST_URL}?{urlencode([('where', where), ('order_by', 'uin_dat_amf desc'), ('limit', 100)])}"


def recent_filings(rows: list[dict], today: date) -> list[Filing]:
    """The register's rows that have a file and a day, filed in the last 18 months, as the register ordered them."""
    out = []
    for row in rows:
        try:
            day = date.fromisoformat(str(row["uin_dat_amf"])[:10])
        except (KeyError, ValueError):
            continue
        if row.get("url_de_recuperation") and day >= today - timedelta(days=_CURRENT_DAYS):
            out.append(Filing(day, row.get("informationdeposee_inf_tit_inf") or "", row.get("subtype_of_information") or "",
                              row["url_de_recuperation"]))
    return out


def _has_word(title: str, words: tuple[str, ...]) -> bool:
    return any(w in title.lower() for w in words)


def packages_in_order(filings: list[Filing]) -> list[Filing]:
    """The report packages to try, newest first, except that the newest registration document goes before an annual
    financial report filed no more than 180 days after it."""
    found = sorted((f for f in filings if f.suffix in _PACKAGE_SUFFIXES and not _has_word(f.title, _NOT_AN_ANNUAL_REPORT)),
                   key=lambda f: f.day, reverse=True)
    registration = next((f for f in found if f.kind == REGISTRATION_DOCUMENT), None)
    other = next((f for f in found if f.kind != REGISTRATION_DOCUMENT), None)
    first = other if registration is None or (other and other.day > registration.day + timedelta(days=_LATE_DAYS)) else registration
    return [first, *(f for f in found if f is not first)] if first else []


def newest_report_pdf(filings: list[Filing]) -> Filing | None:
    pdfs = [f for f in filings if f.suffix == ".pdf" and not _has_word(f.title, _NOT_A_REPORT_PDF)]
    return max(pdfs, key=lambda f: f.day, default=None)


def package_period_end(path: Path) -> str | None:
    """The latest period end (ISO day) the package states. ValueError: it holds no report."""
    try:
        text, facts = parse_file(path)
    except Exception as exc:  # noqa: BLE001 -- a damaged or encrypted ZIP and bad XML raise many kinds of error
        raise ValueError(f"unreadable package: {exc}") from exc
    if not text.strip() or not facts:
        raise ValueError("no report text or no tagged figure")
    return max((f.period_end for f in facts if f.period_end), default=None)


async def _load(session: RegisterSession, company: CompanyRef, filing: Filing, known: dict[str, DiscoveredDocument]
                ) -> tuple[DiscoveredDocument | None, int | str]:
    """The filing as a stored document, or why not: the status the register gave, 0 for no connection, or a text."""
    candidate = CandidateDocumentLink(url=filing.url, doc_type=DocType.ANNUAL_REPORT_10K, link_text=file_title(filing))
    stored = await session.download(company, candidate, REGISTER, known)
    if not stored:
        status = session.last_status(filing.url)
        return None, status if status not in (None, 200) else "no report in the file"
    doc = stored[0]
    path, end = Path(doc.local_path), None
    try:
        if filing.suffix == ".pdf":
            if not path.read_bytes().startswith(b"%PDF-"):
                raise ValueError("not a PDF")
        else:
            end = await asyncio.to_thread(package_period_end, path)
    except (ValueError, OSError) as exc:
        logger.info("The file %s holds no report: %s", filing.url, exc)
        path.unlink(missing_ok=True)
        return None, "no report in the file"
    year = int(end[:4]) if end else doc.reporting_year or reporting_year(filing.title, "")
    return doc.model_copy(update={"filing_register": REGISTER, "company_match": "identifier", "reporting_year": year, "period_end": end}), 200


async def fetch(session: RegisterSession, company: CompanyRef, isin: str, doc_types: list[DocType] | None, today: date,
                known: dict[str, DiscoveredDocument]) -> RegisterResult:
    """The company's newest annual report from the register, or the note about why there is none."""
    if doc_types and DocType.ANNUAL_REPORT_10K not in doc_types:
        return RegisterResult()
    status, response = await session.get_list(REGISTER, list_url(isin))
    if status != 200:
        return RegisterResult(notes=[notes.unavailable(REGISTER, status)])
    try:
        filings = recent_filings(response.json()["results"], today)
    except (ValueError, KeyError, TypeError):
        return RegisterResult(notes=[notes.unavailable(REGISTER, status)])
    queue = packages_in_order(filings)[:_MAX_TRIES]
    if pdf := newest_report_pdf(filings):
        queue.append(pdf)  # a PDF is tried when no package gave a report
    first_failure: tuple[Filing, int | str] | None = None
    for filing in queue:
        doc, why = await _load(session, company, filing, known)
        if doc:
            return RegisterResult([doc], [notes.loaded(REGISTER, DocType.ANNUAL_REPORT_10K.value, filing.day.isoformat())], annual_loaded=True)
        first_failure = first_failure or (filing, why)
    if first_failure:
        filing, why = first_failure
        return RegisterResult(notes=[notes.listed(REGISTER, DocType.ANNUAL_REPORT_10K.value, filing.title, filing.day.isoformat(), why, filing.url)])
    return RegisterResult(notes=[notes.none(REGISTER, DocType.ANNUAL_REPORT_10K.value)])


async def check(session: RegisterSession, today: date) -> list[tuple[bool, str]]:
    """The line of `arp discover registers`: one small request to the list."""
    status, _ = await session.get(REGISTER, CHECK_URL)
    label = notes.REGISTER_LABELS[REGISTER]
    return [(True, f"{label}: ok") if status == 200 else (False, notes.unavailable(REGISTER, status).message)]
