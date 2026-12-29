"""What ARP keeps of a company's filings with SEC: the list since a day, and the narrative sections of the newest annual report (spec
sec-filings). Kept, so that the company page also works where SEC cannot be reached. One JSON document per company in `app_documents`."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date
from typing import Literal

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.data_hub.sec_sections import Section, SectionName, sections
from arp.ingestion.edgar import EdgarDocumentSource, SecFiling
from arp.ingestion.html_text import extract_html_text
from arp.ingestion.vote_results import say_on_pay_result

SINCE = date(2024, 1, 1)
_FILINGS, _REPORT, _OLDER = "sec_filings", "sec_annual_report", "sec_older_section"
# Each kind of filing the page offers as a filter; the forms as SEC names them, amendments included. Everything else (insider trades,
# prospectus supplements of banks by the thousand) is not kept.
Kind = Literal["annual", "interim", "event", "proxy", "ownership", "other"]
KINDS: dict[Kind, tuple[str, ...]] = {
    "annual": ("10-K", "10-KT", "20-F", "40-F", "ARS"),
    "interim": ("10-Q", "6-K"),
    "event": ("8-K",),
    "proxy": ("DEF 14A", "DEFA14A", "DEFM14A", "DEFC14A", "PRE 14A", "PRER14A", "PREC14A", "PX14A6G"),
    "ownership": ("SC 13D", "SC 13G", "SCHEDULE 13D", "SCHEDULE 13G"),
    "other": ("NT 10-K", "NT 10-Q", "S-4", "SD", "25"),
}
REPORTS = ("10-K", "10-KT", "20-F", "40-F")  # an amendment often holds one item only
_KEPT_PER_KIND = 200  # BlackRock reports its stakes in other companies: 5,000 filings in three years, all on its own list
FORMS = tuple(form + suffix for forms in KINDS.values() for form in forms for suffix in ("", "/A"))


class VoteOnPay(BaseModel):
    """The shareholders' last advisory vote on executive pay, from the 8-K that reports it."""
    accession: str
    support_pct: float  # of the votes for and against
    votes_for: int
    votes_against: int


class StoredFilings(BaseModel):
    as_of: date  # the day SEC was asked
    since: date
    filings: list[SecFiling]  # newest first
    vote_on_pay: VoteOnPay | None = None  # read only with the texts

    def can_answer(self, forms: Iterable[str], filed_to: date | None) -> bool:
        """Whether an empty answer from the list means that there is no such filing: other forms and earlier years are not kept."""
        return all(form.removesuffix("/A") in FORMS for form in forms) and (filed_to is None or filed_to >= self.since)


class StoredSection(BaseModel):
    name: SectionName
    status: str
    text: str


class StoredReport(BaseModel):
    filing: SecFiling
    sections: list[StoredSection]


async def load(dsn: str, source: EdgarDocumentSource, cik: str, *, since: date = SINCE, texts: bool = False) -> tuple[int, list[Section]]:
    """Stores the company's filings and, with `texts`, the sections of its newest annual report. A report already stored is not read again.
    Raises httpx.HTTPError; what was stored before then stays."""
    found = (await source.search_filings(cik, FORMS, filed_from=since.isoformat())).filings
    found = newest_of_each_kind(found)
    before = filings(dsn, cik)
    kept = StoredFilings(as_of=date.today(), since=since, filings=found, vote_on_pay=before and before.vote_on_pay)
    store_filings(dsn, cik, kept)
    if texts and (vote := await _last_vote_on_pay(source, found, kept.vote_on_pay)) != kept.vote_on_pay:
        store_filings(dsn, cik, kept.model_copy(update={"vote_on_pay": vote}))
    newest = next((f for f in found if f.form in REPORTS), None)
    if not texts or newest is None:
        return len(found), []
    stored = report(dsn, cik)
    if stored and stored.filing.accession == newest.accession:
        return len(found), []
    read = sections(extract_html_text(await source.fetch_html(newest.url)), newest.form)
    store_report(dsn, cik, newest, read)
    return len(found), read


async def _last_vote_on_pay(source: EdgarDocumentSource, found: list[SecFiling], known: VoteOnPay | None) -> VoteOnPay | None:
    """The result in the newest 8-K about a shareholder meeting that has one; only filings newer than the known one are read."""
    for filing in (f for f in found if f.form.startswith("8-K") and "5.07" in f.items.split(",")):
        if known and filing.accession == known.accession:
            return known
        if vote := vote_on_pay(filing, await source.fetch_html(filing.url)):
            return vote
    return known


def vote_on_pay(filing: SecFiling, html: str) -> VoteOnPay | None:
    result = say_on_pay_result(html)
    return result and VoteOnPay(accession=filing.accession, support_pct=result["support_pct"], votes_for=result["for"], votes_against=result["against"])


async def older_section(dsn: str, source: EdgarDocumentSource, filing: SecFiling, name: SectionName) -> str:
    """One section of a report that is not the newest one; empty when it is not found. Kept, so that SEC is asked once per report.
    Raises httpx.HTTPError."""
    kept, key = JsonDocumentRepo(dsn, _OLDER), f"{filing.accession}:{name}"
    if stored := kept.get(key):
        return str(stored["text"])
    read = sections(extract_html_text(await source.fetch_html(filing.url)), filing.form)
    text = next(s.text for s in read if s.name == name)
    kept.put(key, {"text": text})
    return text


def kind_of(form: str) -> Kind:
    return next(kind for kind, forms in KINDS.items() if form.removesuffix("/A") in forms)


def newest_of_each_kind(found: list[SecFiling]) -> list[SecFiling]:
    seen: Counter[str] = Counter()
    kept = []
    for filing in found:
        kind = kind_of(filing.form)
        seen[kind] += 1
        if seen[kind] <= _KEPT_PER_KIND:
            kept.append(filing)
    return kept


def store_filings(dsn: str, cik: str, kept: StoredFilings) -> None:
    JsonDocumentRepo(dsn, _FILINGS).put(_key(cik), kept.model_dump(mode="json"))


def store_report(dsn: str, cik: str, filing: SecFiling, read: list[Section]) -> None:
    kept = StoredReport(filing=filing, sections=[StoredSection(name=s.name, status=s.status, text=s.text) for s in read])
    JsonDocumentRepo(dsn, _REPORT).put(_key(cik), kept.model_dump(mode="json"))


def filings(dsn: str, cik: str) -> StoredFilings | None:
    stored = JsonDocumentRepo(dsn, _FILINGS).get(_key(cik))
    return stored and StoredFilings.model_validate(stored)


def report(dsn: str, cik: str) -> StoredReport | None:
    stored = JsonDocumentRepo(dsn, _REPORT).get(_key(cik))
    return stored and StoredReport.model_validate(stored)


def _key(cik: str) -> str:
    return str(int(cik))
