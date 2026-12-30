"""Brazil: the open data of the CVM (dados.cvm.gov.br). Two list files per year (filings, stock codes) give the company and its
reports; the reports themselves are on a second server (rad.cvm.gov.br) that may refuse us, and then the report is only listed.
Slice 2 of spec national-filing-registers."""

from __future__ import annotations

import asyncio
import csv
import io
import re
import zipfile
import zlib
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import arp.discovery.registers.notes as notes
from arp.db.doc_identity import reporting_year
from arp.discovery.crawler import CandidateDocumentLink
from arp.discovery.registers.client import RegisterSession
from arp.discovery.registers.names import file_title, with_year
from arp.discovery.registers.result import RegisterResult
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.discovery import DiscoveredDocument

REGISTER = "br"
_BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"
FILINGS_URL = _BASE + "/IPE/DADOS/ipe_cia_aberta_{year}.zip"
CODES_URL = _BASE + "/FCA/DADOS/fca_cia_aberta_{year}.zip"
KEEP_DAYS = 7
ANNUAL_STATEMENTS = "Demonstrações Financeiras Anuais Completas"
ANNUAL_REPORT = "Relatório Anual"
SUSTAINABILITY_CATEGORIES = {
    "Relatório de Sustentabilidade", "Relato Integrado",
    "Relatório de Informações Financeiras Relacionadas à Sustentabilidade - Padrão ISSB",
}
_CURRENT_DAYS = 548
_ANNUAL, _SUSTAINABILITY = DocType.ANNUAL_REPORT_10K.value, DocType.SUSTAINABILITY_REPORT.value


@dataclass(frozen=True)
class Filing:
    cnpj: str
    period: date  # Data_Referencia
    filed: date  # Data_Entrega
    version: int
    category: str
    kind: str
    subject: str
    link: str
    protocol: str

    @property
    def title(self) -> str:
        return self.subject or self.kind or self.category


@dataclass(frozen=True)
class Lists:
    """The two list files of two years, read: stock codes with the company they belong to, and the reports by company."""

    codes: list[tuple[str, str]]
    filings: dict[str, list[Filing]]


def _csv_rows(data: bytes, member_stem: str) -> list[dict]:
    """The rows of the CSV in the ZIP whose name starts with `member_stem`; Latin-1, `;` between the columns."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next((n for n in z.namelist() if Path(n).name.lower().startswith(member_stem)), None)
        if name is None:  # a StopIteration would not survive the thread it is read in
            raise ValueError(f"no {member_stem} file in the ZIP")
        text = z.read(name).decode("latin-1")
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _filing(row: dict) -> Filing | None:
    """The row as a report of a kind we want, or None."""
    kind, category = row.get("Tipo", ""), row.get("Categoria", "")
    if kind not in (ANNUAL_STATEMENTS, ANNUAL_REPORT) and category not in SUSTAINABILITY_CATEGORIES:
        return None
    period, filed = _day(row.get("Data_Referencia")), _day(row.get("Data_Entrega"))
    if not (period and filed and row.get("Link_Download")):
        return None
    version = int(row["Versao"]) if (row.get("Versao") or "").isdigit() else 0
    return Filing(row.get("CNPJ_Companhia", ""), period, filed, version, category, kind, row.get("Assunto", ""), row["Link_Download"],
                  row.get("Protocolo_Entrega", ""))


def read_lists(filing_files: list[bytes], code_files: list[bytes]) -> Lists:
    """The list files read (a missing year is simply left out)."""
    codes = [(r["Codigo_Negociacao"].upper(), r["CNPJ_Companhia"]) for data in code_files
             for r in _csv_rows(data, "fca_cia_aberta_valor_mobiliario") if r.get("Codigo_Negociacao")]
    filings: dict[str, list[Filing]] = {}
    for data in filing_files:
        for row in _csv_rows(data, "ipe_cia_aberta"):
            if filing := _filing(row):
                filings.setdefault(filing.cnpj, []).append(filing)
    return Lists(codes, filings)


def company_cnpj(codes: list[tuple[str, str]], isin: str) -> str | None:
    """The one company whose stock code is the ISIN's ticker root (characters 3 to 6) and one or two digits."""
    pattern = re.compile(rf"{re.escape(isin[2:6].upper())}\d{{1,2}}")
    found = {cnpj for code, cnpj in codes if pattern.fullmatch(code)}
    return found.pop() if len(found) == 1 else None


def newest(filings: list[Filing], doc_type: str, today: date) -> Filing | None:
    """The report to load: latest reference date, a "Relatório Anual" before annual statements of the same date, then the
    highest version, then the latest delivery; filed in the last 18 months."""
    def wanted(f: Filing) -> bool:
        if doc_type == _SUSTAINABILITY:
            return f.category in SUSTAINABILITY_CATEGORIES
        return f.kind in (ANNUAL_STATEMENTS, ANNUAL_REPORT)

    recent = [f for f in filings if wanted(f) and f.filed >= today - timedelta(days=_CURRENT_DAYS)]
    return max(recent, key=lambda f: (f.period, f.kind == ANNUAL_REPORT, f.version, f.filed), default=None)


def _is_list(body: bytes) -> bool:
    """Whether the file is a ZIP that reads to its end: only such a file is kept (a damaged one would fail for 7 days)."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            return z.testzip() is None
    except (zipfile.BadZipFile, zlib.error, RuntimeError, OSError):
        return False


async def _fetch_lists(session: RegisterSession, today: date) -> Lists | int:
    """The lists of this year and last year, or the status of the one that failed. A year that answers 404 is empty."""
    bodies: dict[str, list[bytes]] = {"filings": [], "codes": []}
    for kind, template in (("filings", FILINGS_URL), ("codes", CODES_URL)):
        for year in (today.year, today.year - 1):
            status, body = await session.get_kept(REGISTER, template.format(year=year), KEEP_DAYS, _is_list)
            if status not in (200, 404):
                return status
            if body is not None:
                bodies[kind].append(body)
    try:
        return await asyncio.to_thread(read_lists, bodies["filings"], bodies["codes"])
    except (zipfile.BadZipFile, ValueError, KeyError, UnicodeDecodeError, csv.Error):
        return 0  # a file that is a ZIP but not the list: the register did not answer


async def _load(session: RegisterSession, company: CompanyRef, filing: Filing, doc_type: str,
                known: dict[str, DiscoveredDocument]) -> tuple[DiscoveredDocument | None, int | str]:
    """The report as a stored document, or why not: the status the server gave, 0 for no connection, or a text."""
    candidate = CandidateDocumentLink(url=filing.link, doc_type=DocType(doc_type), link_text=file_title(filing.title, filing.protocol))
    stored = await session.download(company, candidate, REGISTER, known)
    if stored and Path(stored[0].local_path).read_bytes()[:5] == b"%PDF-":
        # The year is the one the subject states, else the one the PDF states, else the reference date's: a few companies type
        # the filing day as the reference date (B3 "Relatório Anual 2025", dated 2026-03-30). The file name is made to read this
        # year too, so step 2 and the later steps agree. The period end (decision 10) is always the reference date.
        year = reporting_year(filing.title, "") or stored[0].reporting_year or filing.period.year
        update = {"filing_register": REGISTER, "company_match": "identifier", "period_end": filing.period.isoformat(),
                  "reporting_year": year}
        update["local_path"] = str(with_year(Path(stored[0].local_path), filing.title, filing.protocol, year))
        return stored[0].model_copy(update=update), 200
    if stored:  # a page and not a report
        Path(stored[0].local_path).unlink(missing_ok=True)
    status = session.last_status(filing.link)
    return None, status if not stored and status not in (None, 200) else "no report in the file"


async def fetch(session: RegisterSession, company: CompanyRef, isin: str, doc_types: list[DocType] | None, today: date,
                known: dict[str, DiscoveredDocument]) -> RegisterResult:
    """The company's newest annual report and sustainability report from the register, and a note for each type."""
    wanted = [t for t in (_ANNUAL, _SUSTAINABILITY) if not doc_types or DocType(t) in doc_types]
    if not wanted:
        return RegisterResult()
    lists = await session.once(f"{REGISTER}:lists", lambda: _fetch_lists(session, today))
    if isinstance(lists, int):
        return RegisterResult(notes=[notes.unavailable(REGISTER, lists)])
    cnpj = company_cnpj(lists.codes, isin)
    if cnpj is None:
        return RegisterResult(notes=[notes.not_mapped(REGISTER, isin)])
    result = RegisterResult()
    for doc_type in wanted:
        filing = newest(lists.filings.get(cnpj, []), doc_type, today)
        if filing is None:
            result.notes.append(notes.none(REGISTER, doc_type))
            continue
        doc, why = await _load(session, company, filing, doc_type, known)
        day = filing.filed.isoformat()
        if doc is None:
            result.notes.append(notes.listed(REGISTER, doc_type, filing.title, day, why, filing.link))
            continue
        result.documents.append(doc)
        result.notes.append(notes.loaded(REGISTER, doc_type, day))
        result.annual_loaded = result.annual_loaded or doc_type == _ANNUAL
    return result


async def check(session: RegisterSession, today: date) -> list[tuple[bool, str]]:
    """The lines of `arp discover registers`: the list answers, and one report is asked for."""
    label = notes.REGISTER_LABELS[REGISTER]
    for year in (today.year, today.year - 1):  # this year's file is missing in early January
        status, response = await session.get(REGISTER, FILINGS_URL.format(year=year))
        if status != 404:
            break
    if status != 200 or response is None:
        return [(False, notes.unavailable(REGISTER, status).message)]
    try:
        rows = await asyncio.to_thread(_csv_rows, response.content, "ipe_cia_aberta")
    except (zipfile.BadZipFile, ValueError, KeyError, UnicodeDecodeError, csv.Error):
        return [(False, notes.unavailable(REGISTER, 0).message)]
    first = next((r for r in rows if r.get("Tipo") == ANNUAL_STATEMENTS and r.get("Link_Download")), None)
    if first is None:
        return [(True, f"{label}: ok"), (False, f"{label}, reports: no annual statements in the list")]
    report_status, report = await session.get(REGISTER, first["Link_Download"])
    if report_status == 200 and report is not None and report.content[:5] == b"%PDF-":
        reports = (True, f"{label}, reports: ok")
    elif report_status == 200:
        reports = (False, f"{label}, reports: not a PDF")
    else:
        reports = (False, f"{label}, reports: " + ("no connection" if report_status == 0 else f"refused ({report_status})"))
    return [(True, f"{label}: ok"), reports]
