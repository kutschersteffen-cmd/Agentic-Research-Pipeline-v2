"""Japan: EDINET, the Financial Services Agency's disclosure system (needs a key). Slice 3 of spec national-filing-registers.

EDINET lists filings by day only, so the way to a company's annual report is: ticker or ISIN -> securities code -> EDINET code
(the code list) -> the days on which the company can have filed (three months after its year end) -> the report's PDF."""

from __future__ import annotations

import calendar
import csv
import io
import logging
import re
import zipfile
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import arp.discovery.registers.notes as notes
from arp.discovery.crawler import CandidateDocumentLink
from arp.discovery.registers.client import KEYED, RegisterSession, embedded_status
from arp.discovery.registers.kept import Kept
from arp.discovery.registers.result import RegisterResult, Stop
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.discovery import DiscoveredDocument

logger = logging.getLogger(__name__)

REGISTER = "jp"
API = "https://api.edinet-fsa.go.jp/api/v2"
CODE_LIST_URL = "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip"
OPENFIGI_URL = "https://api.openfigi.com/v3/mapping"
ANNUAL_SECURITIES_REPORT = "120"  # EDINET's document type code
_SETTING = KEYED[REGISTER][3]
_CURRENT_DAYS = 548  # the limit ESEF uses for a current annual report
_DUE_DAYS, _EARLIEST_DAYS = 105, 30  # days after the year end between which the annual report is filed
_YOUNG_DAYS = 2  # a day this young may still get filings: it is read again
_TOKYO_TICKER = re.compile(r"^(\d[\dA-Z]{3})(?:[. ].*)?$")
_YEAR_END = re.compile(r"(\d{1,2})月(\d{1,2})日")


@dataclass(frozen=True)
class Report:
    doc_id: str
    title: str
    period_end: str
    filed: str  # the filing day


def tokyo_code(ticker: str | None) -> str | None:
    """The four characters of a Tokyo ticker such as `7203`, `285A` or `7203.T`; None for any other ticker."""
    match = _TOKYO_TICKER.match(ticker.strip()) if ticker else None
    return match.group(1) if match else None


def latest_year_end(month: int, day: int, today: date, back: int = 0) -> date:
    """The last day on or before `today` that falls on month/day, `back` financial years earlier."""
    def in_year(year: int) -> date:
        return date(year, month, min(day, calendar.monthrange(year, month)[1]))
    year = today.year if in_year(today.year) <= today else today.year - 1
    return in_year(year - back)


def report_days(year_end: date, today: date) -> list[date]:
    """The weekdays on which the report of this financial year can have been filed, the latest first: from 105 days after the
    year end (or today, if earlier) back to 30 days after it."""
    start, stop = min(year_end + timedelta(days=_DUE_DAYS), today), year_end + timedelta(days=_EARLIEST_DAYS)
    return [d for n in range((start - stop).days + 1) if (d := start - timedelta(days=n)).weekday() < 5]


def _refused(session: RegisterSession) -> Stop:
    session.refuse_key(REGISTER)
    return Stop(notes.key_refused(REGISTER, _SETTING))


def check_answer(session: RegisterSession, status: int, response) -> None:
    """Raises Stop for what EDINET answers when it did not give what was asked. `status` is the one EDINET meant: an error it
    reports inside a 200 answer counts (arp.discovery.registers.client)."""
    if status == 401:
        raise _refused(session)
    if status != 200 or response is None:
        raise Stop(notes.unavailable(REGISTER, status))


def check_url() -> str:
    yesterday = (datetime.now(UTC) + timedelta(hours=9) - timedelta(days=1)).date().isoformat()  # yesterday in Tokyo
    return f"{API}/documents.json?date={yesterday}&type=2"


async def check(session: RegisterSession, today: date) -> list[tuple[bool, str]]:
    """The line of `arp discover registers`: one list request."""
    try:
        if not session.key(REGISTER):
            raise Stop(notes.needs_key(REGISTER, _SETTING))
        status, response = await session.get(REGISTER, check_url())
        check_answer(session, status, response)
    except Stop as stop:
        return [(False, stop.note.message)]
    return [(True, f"{notes.REGISTER_LABELS[REGISTER]}: ok")]


async def _securities_code(session: RegisterSession, kept: Kept, company: CompanyRef, isin: str) -> str | None:
    """The four characters of the company's Tokyo securities code: its ticker, else what OpenFIGI says for its ISIN."""
    if code := tokyo_code(company.ticker):
        return code
    if (stored := kept.get(f"figi:{isin}")) is not None:
        return stored["code"]
    body = [{"idType": "ID_ISIN", "idValue": isin, "exchCode": "JP"}]
    status, response = await session.get_list(REGISTER, OPENFIGI_URL, "POST", json=body)
    if status != 200 or response is None:
        raise Stop(notes.code_unknown(REGISTER, status))
    try:
        found = (tokyo_code(row.get("ticker")) for row in response.json()[0].get("data") or [])
        code = next((c for c in found if c), None)
    except (ValueError, KeyError, IndexError, AttributeError, TypeError):
        raise Stop(notes.code_unknown(REGISTER, "unreadable answer")) from None
    kept.put(f"figi:{isin}", {"code": code})
    return code


def _parse_code_list(content: bytes) -> dict[str, list[str]]:
    """`EdinetcodeDlInfo.csv` (cp932) as {securities code: [EDINET code, year end]}; its first line is the date and the count,
    the second the column names."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
        text = io.TextIOWrapper(io.BytesIO(archive.read(name)), encoding="cp932", newline="")
    rows = list(csv.reader(text))[2:]
    return {row[11]: [row[0], row[5]] for row in rows if len(row) > 11 and row[11].strip()}


def _readable_code_list(body: bytes) -> bool:
    try:
        _parse_code_list(body)
    except (zipfile.BadZipFile, StopIteration, UnicodeDecodeError, csv.Error, zlib.error, RuntimeError, EOFError):
        return False
    return True


async def _code_list(session: RegisterSession) -> tuple[dict[str, list[str]], Stop | None]:
    """The code list (a file kept in the cache folder for 30 days), or why there is none."""
    status, body = await session.get_kept(REGISTER, CODE_LIST_URL, 30, _readable_code_list)
    if status == 401:
        return {}, _refused(session)
    if status != 200 or body is None:
        return {}, Stop(notes.unavailable(REGISTER, status if status else "unreadable answer"))
    return _parse_code_list(body), None


async def _edinet_code(session: RegisterSession, code: str) -> list[str] | None:
    """`[EDINET code, year end "3月31日"]` of the company with the securities code `code` + "0", else None."""
    codes, why = await session.once("jp:codes", lambda: _code_list(session))  # read once per run, however many companies ask
    if why:
        raise why
    return codes.get(code + "0")


def _annual_reports(results: list[dict]) -> list[dict]:
    """The annual securities reports of a day's answer that are still in force, reduced to what is looked at later."""
    return [{"docID": r["docID"], "edinetCode": r["edinetCode"], "periodEnd": r.get("periodEnd"), "title": r.get("docDescription") or "",
             "filed": str(r.get("submitDateTime") or "")[:10]}
            for r in results if r.get("docTypeCode") == ANNUAL_SECURITIES_REPORT and r.get("docID") and r.get("edinetCode")
            and str(r.get("withdrawalStatus") or "0") not in ("1", "2")]


async def _read_day(session: RegisterSession, kept: Kept, day: date, today: date) -> list[dict]:
    """The annual reports filed on `day`. A day older than two days is read once and kept for all companies; a younger one
    may still get filings, so it is read again in the next run, but once per run."""
    if (today - day).days > _YOUNG_DAYS:
        return await _day_from_register(session, kept, day, kept_days=True)
    return await session.once(f"jp:day:{day}", lambda: _day_from_register(session, kept, day, kept_days=False))


async def _day_from_register(session: RegisterSession, kept: Kept, day: date, *, kept_days: bool) -> list[dict]:
    async with session.turn("jp:days"):
        if kept_days and (stored := kept.get(f"day:{day}")) is not None:
            return stored
        status, response = await session.get_list(REGISTER, f"{API}/documents.json?{urlencode([('date', day.isoformat()), ('type', 2)])}")
        check_answer(session, status, response)
        try:
            reports = _annual_reports(response.json().get("results") or [])
        except (ValueError, KeyError, AttributeError, TypeError):
            raise Stop(notes.unavailable(REGISTER, "unreadable answer")) from None
        if kept_days:
            kept.put(f"day:{day}", reports)
        return reports


async def _find_report(session: RegisterSession, kept: Kept, edinet_code: str, year_end: tuple[int, int], today: date) -> Report | None:
    """The company's newest annual report filed in the last 18 months: the days after its latest year end, else those after
    the year end before."""
    for back in (0, 1):
        for day in report_days(latest_year_end(*year_end, today, back), today):
            mine = [r for r in await _read_day(session, kept, day, today) if r["edinetCode"] == edinet_code]
            if mine:
                found = max(mine, key=lambda r: r["filed"])
                current = found["filed"] >= (today - timedelta(days=_CURRENT_DAYS)).isoformat() and found["periodEnd"]
                return Report(found["docID"], found["title"], found["periodEnd"], found["filed"]) if current else None
    return None


async def _load(session: RegisterSession, company: CompanyRef, report: Report, edinet_code: str,
                known: dict[str, DiscoveredDocument]) -> tuple[DiscoveredDocument | None, int | str]:
    """The report's PDF as a stored document, or why not: the status EDINET gave, 0 for no connection, or a text."""
    url = f"{API}/documents/{report.doc_id}?{urlencode([('type', 2)])}"
    candidate = CandidateDocumentLink(url=url, doc_type=DocType.ANNUAL_REPORT_10K,
                                      link_text=f"{edinet_code}-annual-report-{report.period_end}-{report.doc_id}")
    stored = await session.download(company, candidate, REGISTER, known)
    if not stored:
        status = session.last_status(url)
        if status == 401:
            raise _refused(session)
        return None, status if status not in (None, 200) else "no report in the file"
    doc, path = stored[0], Path(stored[0].local_path)
    data = path.read_bytes()
    if not data.startswith(b"%PDF-"):  # EDINET answers an error with a JSON body, also under status 200
        path.unlink(missing_ok=True)
        if (embedded := embedded_status(data)) == 401:
            raise _refused(session)
        return None, embedded or "no report in the file"
    if path.suffix != ".pdf":
        path = path.rename(path.with_suffix(".pdf"))
    return doc.model_copy(update={"local_path": str(path), "filing_register": REGISTER, "company_match": "identifier",
                                  "reporting_year": int(report.period_end[:4]), "period_end": report.period_end}), 200


async def _search(session: RegisterSession, company: CompanyRef, isin: str, today: date, known: dict[str, DiscoveredDocument]) -> RegisterResult:
    kept = Kept(session.settings)
    code = await _securities_code(session, kept, company, isin)
    entry = await _edinet_code(session, code) if code else None
    if not entry:
        return RegisterResult(notes=[notes.not_mapped(REGISTER, isin)])
    edinet_code, year_end = entry
    document = DocType.ANNUAL_REPORT_10K.value
    if not (match := _YEAR_END.search(year_end)):
        return RegisterResult(notes=[notes.none(REGISTER, document)])
    report = await _find_report(session, kept, edinet_code, (int(match[1]), int(match[2])), today)
    if report is None:
        return RegisterResult(notes=[notes.none(REGISTER, document)])
    doc, why = await _load(session, company, report, edinet_code, known)
    if doc:
        return RegisterResult([doc], [notes.loaded(REGISTER, document, report.filed)], annual_loaded=True)
    link = f"{API}/documents/{report.doc_id}?type=2"
    return RegisterResult(notes=[notes.listed(REGISTER, document, report.title, report.filed, why, link)])


async def fetch(session: RegisterSession, company: CompanyRef, isin: str, doc_types: list[DocType] | None, today: date,
                known: dict[str, DiscoveredDocument]) -> RegisterResult:
    """The company's newest annual securities report from EDINET, or the note about why there is none."""
    if doc_types and DocType.ANNUAL_REPORT_10K not in doc_types:
        return RegisterResult()
    if session.key_refused(REGISTER):
        return RegisterResult(notes=[notes.key_refused(REGISTER, _SETTING)])
    if not session.key(REGISTER):
        return RegisterResult(notes=[notes.needs_key(REGISTER, _SETTING)])
    try:
        return await _search(session, company, isin, today, known)
    except Stop as stop:
        return RegisterResult(notes=[stop.note])
