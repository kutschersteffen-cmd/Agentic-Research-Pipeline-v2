"""Load proxy statements and the governance facts read from them (spec stewardiq-stewardos, slices 1-2) into
`vote_documents` and `vote_governance_facts`, for `arp voting load-demo <dir>`.

`<dir>/documents.json` lists `{file, isin, title, form, filed_at, source_url, company?, cik?}` for each
`<dir>/documents/<file>` (an .htm proxy statement); with `company` and `cik` the loader also makes the registry company
(found by ISIN or CIK, else created) and sets `company_uuid` on the meetings of that ISIN that the facts name.
`<dir>/facts.json` lists `{isin, meeting_date, file, director_name?, fact_key, value_num | value_bool | value_text, page,
quote, fiscal_period?, record_date?}`: the meeting is our own `vote_meetings` row of that ISIN and date (another source's when we have none), the document
the `file` of documents.json. A `record_date` sets that of the meeting (entries of one meeting must agree).
Ids come from the content, so re-running loads nothing twice.

Two more files are optional. `<dir>/committees.json` lists `{isin, meeting_date, file, committees: [{name, topics, chair, members?, page?, quote}]}`:
the committees of that meeting, each with a quote that stands in the `file`. `<dir>/figures.json` lists `{isin, meeting_date, file, fiscal_year,
revenue, revenue_before, operating_income, net_income, quarter?: {end, revenue, revenue_before}, series: [{year, ceo_pay, tsr, peer_tsr}]}`: the
figures the loading of the filings would read from the SEC, of the meeting whose proxy statement is the `file`. A list that is stored already is left as it is."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

from sqlalchemy import func, select

from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db import companies
from arp.db.models import IdScheme
from arp.db.postgres_models import StwCompanyModel, VoteDocumentModel, VoteGovernanceFactModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_builder, vote_figures, vote_store
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.platform.storage.document_blob_store import blob_store_for, upload_or_fail
from arp.platform.storage.indexing_config import IndexingConfig

_SKIP = {"script", "style"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag, attrs):
        self._hidden += tag in _SKIP

    def handle_endtag(self, tag):
        self._hidden -= tag in _SKIP

    def handle_data(self, data):
        if not self._hidden:
            self.parts.append(data)


def html_text(raw: str) -> str:
    parser = _Text()
    parser.feed(raw)
    return " ".join(" ".join(parser.parts).split())


def _stw_company(s, isin: str) -> str | None:
    """The stewardship company of an ISIN; `isin_<ISIN>` is how intake and seed-demo key companies."""
    return s.scalar(select(StwCompanyModel.company_id).where(func.lower(StwCompanyModel.company_id) == f"isin_{isin}".lower()))


def _meeting(s, isin: str, meeting_date: str) -> str:
    """Our own meeting (`vds`) of that day, because the research belongs to our own votes; another source's only when we have none."""
    start = datetime.combine(date.fromisoformat(meeting_date), datetime.min.time(), UTC)
    rows = s.execute(
        select(VoteMeetingModel.meeting_id, VoteMeetingModel.source).where(
            VoteMeetingModel.isin == isin, VoteMeetingModel.meeting_date >= start, VoteMeetingModel.meeting_date < start + timedelta(days=1),
        )
    ).all()
    found = [r.meeting_id for r in rows if r.source == HOUSE_SOURCE] or [r.meeting_id for r in rows]
    if not found:
        raise ClientInputError(f"No meeting for {isin} {meeting_date}")
    if len(found) > 1:
        raise ClientInputError(f"Several meetings for {isin} {meeting_date}")
    return found[0]


def _registry_company(s, entry: dict) -> uuid.UUID:
    found = companies.resolve(s, [(IdScheme.ISIN, entry["isin"]), (IdScheme.CIK, entry["cik"])], name=entry["company"], allow_create=True)
    if found.company_id is None:
        raise ClientInputError(f"ISIN {entry['isin']} and CIK {entry['cik']} belong to different companies")
    return found.company_id


def _documents(s, directory: Path) -> tuple[dict[str, str], int]:
    """Store the listed documents; returns (file name -> document_id, how many were new)."""
    ids, created = {}, 0
    blobs = blob_store_for(IndexingConfig.from_settings(get_settings()))
    for entry in json.loads((directory / "documents.json").read_text()):
        raw = (directory / "documents" / entry["file"]).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        upload_or_fail(blobs, digest, raw)  # the original is shown next to the facts read from it
        ids[entry["file"]] = f"vdoc_{digest[:12]}"
        if s.get(VoteDocumentModel, ids[entry["file"]]) is None:
            s.add(VoteDocumentModel(
                document_id=ids[entry["file"]], company_id=_stw_company(s, entry["isin"]), title=entry["title"],
                form=entry.get("form"), filed_at=date.fromisoformat(entry["filed_at"]) if entry.get("filed_at") else None,
                source_url=entry.get("source_url"), sha256=digest, text=html_text(raw.decode("utf-8", "replace")),
            ))  # fmt: skip
            created += 1
    s.flush()
    return ids, created


def _optional(directory: Path, name: str) -> list[dict]:
    path = directory / name
    return json.loads(path.read_text()) if path.exists() else []


def _committees(s, directory: Path, documents: dict[str, str]) -> int:
    """Store the committees of the meetings in committees.json that have none like them yet; returns how many meetings were written."""
    written = 0
    for entry in _optional(directory, "committees.json"):
        meeting_id = _meeting(s, entry["isin"], entry["meeting_date"])
        given = [{**c, "document_id": documents[entry["file"]]} for c in entry["committees"]]
        same = lambda c: {k: c.get(k) for k in ("name", "topics", "chair", "quote")}  # noqa: E731
        if [same(c) for c in vote_builder.committees_of(s, meeting_id)] != [same(c) for c in given]:
            vote_builder.put_committees(s, meeting_id, given, "load-demo")
            written += 1
    return written


def _figures(s, dsn: str, directory: Path, documents: dict[str, str]) -> int:
    """Store the figures of the meetings in figures.json that differ from those stored; returns how many meetings were written."""
    written = 0
    for entry in _optional(directory, "figures.json"):
        meeting_id = _meeting(s, entry["isin"], entry["meeting_date"])
        document_id = documents[entry["file"]]
        figures = {k: entry.get(k) for k in ("fiscal_year", "revenue", "revenue_before", "operating_income", "net_income", "quarter")}
        figures |= {"series": entry["series"], "documents": {"series": document_id, "financials": "the demo folder"}}
        stored = vote_figures.get(dsn, meeting_id)
        if stored is not None and {k: v for k, v in stored.items() if k != "history"} == figures:
            continue
        vote_figures.store(dsn, meeting_id, figures, "load-demo")
        vote_figures.store_facts(s, meeting_id, entry["series"], document_id, entry.get("evidence"))
        written += 1
    return written


def load_demo(directory: Path, dsn: str, extras: dict[str, int] | None = None) -> dict[str, int]:
    """Create the documents and facts not stored yet; returns the created counts. `extras`, when given, receives how many meetings
    got committees and figures written from committees.json and figures.json."""
    created = {"documents": 0, "facts": 0}
    meetings: dict[tuple[str, str], str] = {}
    record_dates: dict[str, date] = {}
    with transaction(dsn) as s:
        documents, created["documents"] = _documents(s, directory)
        registry = {e["isin"]: _registry_company(s, e) for e in json.loads((directory / "documents.json").read_text()) if e.get("cik")}
        for fact in json.loads((directory / "facts.json").read_text()):
            when = (fact["isin"], fact["meeting_date"])
            meeting_id = meetings[when] = meetings.get(when) or _meeting(s, *when)
            if fact["isin"] in registry:
                s.get(VoteMeetingModel, meeting_id).company_uuid = registry[fact["isin"]]
            if fact.get("record_date"):
                record_date = date.fromisoformat(fact["record_date"])
                if record_dates.setdefault(meeting_id, record_date) != record_date:
                    raise ClientInputError(f"Conflicting record_date for {fact['isin']} {fact['meeting_date']}")
            fact_id = vote_store.fact_id(meeting_id, fact)
            if s.get(VoteGovernanceFactModel, fact_id) is not None:
                continue
            vote_store.new_fact(s, meeting_id, {**fact, "fact_id": fact_id, "document_id": documents[fact["file"]]}, "demo", "system")
            s.flush()
            created["facts"] += 1
        for meeting_id, record_date in record_dates.items():
            s.get(VoteMeetingModel, meeting_id).record_date = record_date
        extras = {} if extras is None else extras
        extras["committees"] = _committees(s, directory, documents)
        extras["figures"] = _figures(s, dsn, directory, documents)
    return created
