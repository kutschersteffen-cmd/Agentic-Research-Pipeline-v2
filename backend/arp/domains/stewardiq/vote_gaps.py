"""Finding missing facts (spec voting-rules-engine, slice 4): for a meeting, fetch the other filings its missing facts may be
in (the 10-K and the DEF 14A of this meeting), read only those fields, store the grounded facts, log what each key gave and
evaluate the meeting again. A key is `not_found` only when every filing it lists was loaded, belongs to the meeting and was read
without an error and the model gave no value for it; anything else that leaves it without a fact is `error`. Last year's vote on pay
comes from the 8-K with item 5.07 without the model; another key that lists the 8-K is never `not_found`."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

import httpx
from lxml import etree
from sqlalchemy import select

from arp.config import Settings
from arp.db.postgres_models import VoteItemModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_builder, vote_context, vote_facts, vote_lab, vote_season, vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.ingestion import vote_results
from arp.ingestion.edgar import EdgarDocumentSource
from arp.platform.sec_client import SecRefused
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.stewardship import voting, voting_gaps, voting_rules
from arp.stewardship.config_store import PolicyStore

logger = logging.getLogger(__name__)

POLICY = "voting_guidelines"
FORMS = {"DEF 14A": DocType.PROXY_DEF14A, "10-K": DocType.ANNUAL_REPORT_10K}  # the filings a search reads
# A filing belongs to the meeting when it was filed this many days or fewer before it: a proxy statement comes some weeks ahead,
# the 10-K of the year before the meeting a few months ahead. An older one is last year's.
WINDOW_DAYS = {"DEF 14A": 180, "10-K": 450}
SUPPORT = "prior_say_on_pay_support_pct"  # read from the 8-K of the last annual meeting
LAST_MEETING_DAYS = (270, 460)  # how long before this meeting that 8-K was filed
BATCH = 12  # fact keys read, and their facts saved, at a time
PARALLEL = 6  # batches read at the same time: each one reads the whole filing again, a minute or more with a real model
SPECIAL_MEETING_DAYS = 3  # a period of report after the filing date and further than this from the meeting date is another meeting's
NO_RULES = "The active guidelines have no rules"
NO_EDGAR = "EDGAR could not be reached"
NO_MODEL = "The model could not be reached"


def edgar_error(exc: Exception) -> str:
    """What a person reads when SEC gave no filing: its refusal says which setting to change."""
    return str(exc) if isinstance(exc, SecRefused) else NO_EDGAR


@dataclass
class _Filing:
    """What a search got of one form: the stored document, or why there is none."""

    document_id: str | None = None
    title: str | None = None
    filed_at: date | None = None
    error: str | None = None  # no filing of this meeting, or its download failed: every key that lists it is `error`
    asked: set[str] = field(default_factory=set)  # the fact keys read from it
    unread: set[str] = field(default_factory=set)  # of those, the keys whose reading failed
    reads: list[dict] = field(default_factory=list)  # what each batch gave, kept apart: the director numbers are the batch's own

    @property
    def exists(self) -> bool:
        return self.document_id is not None


def _active(dsn: str) -> tuple[dict, int]:
    policies = PolicyStore(dsn)
    version = policies.active_version(POLICY)
    return policies.content(POLICY, version), version


def check_request(dsn: str, meeting_id: str) -> None:
    """Refuse a search the meeting cannot have: NotFound, or VoteRefused 409 (no rules, frozen) and 422 (no CIK)."""
    with transaction(dsn) as s:
        vote_store._meeting(s, meeting_id)
        frozen = vote_store.latest_freeze(s, meeting_id)
        frozen_row = vote_store._row(frozen) if frozen else None
    if "rules" not in _active(dsn)[0]:
        raise VoteRefused(409, NO_RULES)
    vote_season.require_unfrozen(frozen_row)
    target = vote_lab._target(dsn, meeting_id)
    if not target.cik:
        raise VoteRefused(422, f"No CIK for {target.name}")


# The facts a computed key is worked out from: a search asks for these, as a filing never states the computed key.
INPUTS = {
    "tsr_gap_pct": ("tsr_company_value", "tsr_peer_value"),
    "plan_dilution_pct": ("plan_new_shares", "plan_available_shares", "awards_outstanding", "shares_outstanding"),
    "board_tenure_years": ("director_since_year",),
    "prior_say_on_pay_dissent_pct": ("prior_say_on_pay_support_pct",),
    "non_audit_to_audit_fee_ratio": ("audit_fees", "non_audit_fees"),
    "ceo_pay_peer_percentile": ("ceo_total_pay",),
}


def _inputs(key: str, director: str | None) -> list[tuple[str, str | None]]:
    return [(k, director if voting.CATALOGUE[k]["level"] == "director" else None) for k in INPUTS.get(key, ())]


def can_ask(key: str, own: dict[str, dict] | None = None) -> bool:
    """Whether a filing the search reads can state the fact, or what it is worked out from. `own`: own filing criteria."""
    return any(form in FORMS for k in (key, *INPUTS.get(key, ())) for form in _forms(k, own or {}))


def wanted(dsn: str, meeting_id: str, again: tuple[str, str | None] | None = None, own: dict[str, dict] | None = None) -> list[tuple[str, str | None]]:
    """(fact key, director) of every missing or undisclosed fact of the meeting under the active guidelines that a filing can
    hold, and of the inputs of the computed ones that are not stored yet; the order of the items. `again` is a fact a person
    asks for: it comes first, with its inputs, whether or not a rule misses it."""
    content, _ = _active(dsn)
    own = vote_builder.filing_entries(dsn) if own is None else own
    asked: dict[tuple[str, str | None], None] = dict.fromkeys([again, *_inputs(*again)] if again else [])
    with transaction(dsn) as s:
        meeting = vote_store._meeting(s, meeting_id)
        facts, context = vote_store._facts(s, meeting_id), vote_store.meeting_context(s, meeting)
        for item in s.scalars(
            select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id).order_by(VoteItemModel.item_id)
        ):
            for key, director in voting_rules.missing_facts(content, vote_store.item_text(item), facts, context):
                for pair in [(key, director), *_inputs(key, director)]:
                    if (_forms(pair[0], own) or pair[0] in INPUTS) and not _stored(facts, *pair):
                        asked[pair] = None
        for pair in vote_builder.read_by_policies(dsn, own, vote_context.nominees(s, meeting_id)):  # own criteria a shown policy reads
            if not _stored(facts, *pair):
                asked[pair] = None
    return list(asked)


def _stored(facts: list[dict], key: str, director: str | None) -> bool:
    """Whether a grounded fact of the key (of the director) exists, so an input need not be searched for."""
    mine = (director or "").casefold()
    return any(f["grounded"] and f["fact_key"] == key and (f["director_name"] or "").casefold() == mine for f in facts)


def _forms(key: str, own: dict[str, dict] | None = None) -> list[str]:
    return [f for f in ((own or {}).get(key) or voting.CATALOGUE[key])["sources"] if f in ("DEF 14A", "10-K", "8-K")]


async def _fetch(dsn: str, source: EdgarDocumentSource, target: vote_lab._Target, form: str) -> _Filing:
    """The filing of this meeting of one form, stored as a vote document; `error` when there is none or it did not load."""
    ref = CompanyRef(company_id=target.company_uuid, name=target.name, cik=target.cik)
    day = target.meeting_date
    try:
        fetched = await source.fetch(ref, [FORMS[form]], filed_by=day.isoformat() if day else None, strict=True)
    except (httpx.HTTPError, ValueError) as exc:
        return _Filing(error=edgar_error(exc))
    found = next((d for d in fetched if day is None or (vote_lab.filed(d) or day) <= day), None)  # none of them after the meeting
    filed = vote_lab.filed(found) if found else None
    if found is None or (day and filed and (day - filed).days > WINDOW_DAYS[form]):  # none, or the one of an earlier year
        return _Filing(error=f"No {form} of {target.name} filed for the meeting of {day or 'this date'}")
    if form == "DEF 14A" and day and filed and _other_meeting(found.title, filed, day):
        return _Filing(error=f"No {form} of {target.name} filed for the meeting of {day}")
    document_id = await asyncio.to_thread(vote_lab._keep, dsn, found, target.stw_company_id, form)
    return _Filing(document_id, found.title, filed)


async def _vote_on_pay(dsn: str, source: EdgarDocumentSource, target: vote_lab._Target, meeting_id: str, actor: str) -> _Filing:
    """The newest 8-K of the last annual meeting that states the vote on pay, its result stored as a fact. Empty when none does,
    `error` when SEC did not give the filings and none of the others has the result."""
    day = target.meeting_date
    if day is None:
        return _Filing(error="The meeting has no date")
    longest, shortest = (((day - timedelta(days=n)).isoformat()) for n in reversed(LAST_MEETING_DAYS))
    try:
        search = await source.search_filings(target.cik, ("8-K", "8-K/A"), filed_from=longest, filed_to=shortest, items=("5.07",))
    except (httpx.HTTPError, ValueError) as exc:
        return _Filing(error=edgar_error(exc))
    failed = None
    for filing in search.filings:
        try:
            html = await source.fetch_html(filing.url)
            result = vote_results.say_on_pay_result(html)
        except (httpx.HTTPError, etree.ParserError) as exc:  # the second: an empty document
            failed = edgar_error(exc)
            continue
        if result is None:
            continue
        title = f"{target.name} {filing.form} ({filing.filed_at})"
        doc = SourceDocument(company_id=target.company_uuid, doc_type=DocType.OTHER, title=title, source_url=filing.url, published_at=filing.filed_at,
                             full_text=vote_results.text_of(vote_results.lines(html)))
        document_id = await asyncio.to_thread(vote_lab._keep, dsn, doc, target.stw_company_id, "8-K")
        read = {SUPPORT: vote_facts.Read(result["support_pct"], result["quote"])}
        await asyncio.to_thread(_save, dsn, meeting_id, document_id, read, actor, {})
        return _Filing(document_id, title, date.fromisoformat(filing.filed_at))
    return _Filing(error=failed)


def _other_meeting(title: str, filed: date, day: date) -> bool:
    """Whether EDGAR's period of report (in the title) names a meeting that is not this one. Many companies enter their fiscal
    year end or the filing date there instead, so only a period after the filing date, which can only be a meeting, counts."""
    match = re.search(r"\(period (\d{4}-\d{2}-\d{2})\)", title)
    period = date.fromisoformat(match.group(1)) if match else None
    return period is not None and period > filed and abs((period - day).days) > SPECIAL_MEETING_DAYS


async def _read(
    dsn: str, settings: Settings, meeting_id: str, name: str, filings: dict[str, _Filing], asked: list, actor: str, own: dict[str, dict]
) -> None:
    """Read the asked fields of the filings, a batch of keys at a time and `PARALLEL` batches at the same time, and keep the
    facts of each batch as soon as it is read, so a search that is stopped keeps what it read. A batch that fails leaves its
    keys in `filing.unread`."""
    gate, saving = asyncio.Semaphore(PARALLEL), asyncio.Lock()

    async def batch(form: str, filing: _Filing, document: dict, pairs: list, keys: list[str]) -> None:
        fields = vote_facts.field_ids([p for p in pairs if p[0] in keys], form, own)
        async with gate:
            try:
                read = await vote_facts.read_document(document["text"], document["title"], name, settings, form, fields, **({"own": own} if own else {}))
            except Exception as exc:  # noqa: BLE001 - a missing key, a gateway error or a bad answer all end the same way
                logger.warning("Reading %s failed: %s: %s", filing.document_id, type(exc).__name__, exc)
                filing.unread |= set(keys)
                return
        filing.reads.append(read)
        async with saving:
            await asyncio.to_thread(_save, dsn, meeting_id, filing.document_id, read, actor, own)

    jobs = []
    for form, filing in filings.items():
        pairs = [p for p in asked if form in _forms(p[0], own)]
        keys = list(dict.fromkeys(k for k, _ in pairs))
        if not filing.exists or not vote_facts.field_ids(pairs, form, own):
            continue
        filing.asked = set(keys)
        document = await asyncio.to_thread(_text, dsn, filing.document_id)
        jobs += [batch(form, filing, document, pairs, keys[i : i + BATCH]) for i in range(0, len(keys), BATCH)]
    await asyncio.gather(*jobs)


def _save(dsn: str, meeting_id: str, document_id: str | None, read: dict, actor: str, own: dict[str, dict]) -> None:
    with transaction(dsn) as s:
        vote_facts.store_facts(s, meeting_id, document_id, read, actor, own)


def _text(dsn: str, document_id: str | None) -> dict:
    with transaction(dsn) as s:
        return vote_store.get_document(s, document_id)


def _valued(key: str, director: str | None, used: list[_Filing], nominees: set[str]) -> bool:
    """Whether the model gave a value for this key (of this director) that no grounded fact came of: its quote was not in
    the filing, it had no fiscal period, it was not a number, or its director is spelled otherwise than on the ballot."""
    for read in (r for filing in used for r in filing.reads):
        if director is None:
            if key in read:
                return True
            continue
        slots = [n for n in range(1, vote_facts.MAX_DIRECTORS + 1) if f"director_{n}_{key}" in read]
        names = {str(getattr(read.get(f"director_{n}_name"), "value", "")).strip().casefold() for n in slots}
        if director.casefold() in names or names - nominees:
            return True
    return False


def _leaf(key: str, director: str | None, filings: dict[str, _Filing], got: set, nominees: set[str], own: dict[str, dict] | None = None) -> str:
    """`found`, `not_found` (every filing it lists loaded, read, and the model gave no value) or `error`."""
    forms = _forms(key, own)
    used = [filings[f] for f in forms if f in filings and (f != "8-K" or key == SUPPORT)]
    if (key, (director or "").casefold()) in got:
        return "found"
    failed = len(used) < len(forms) or any(f.error or key in f.unread for f in used)
    return "error" if failed or _valued(key, director, used, nominees) else "not_found"


def _result(key: str, director: str | None, filings: dict[str, _Filing], got: set, nominees: set[str], own: dict[str, dict] | None = None) -> dict:
    """What a search gave for one key. A computed key is `found` when its inputs all are; else `error` if one of them
    (or its own reading) failed, else `not_found`."""
    parts = [_leaf(key, director, filings, got, nominees, own)] if _forms(key, own) else []
    inputs = [_leaf(k, d, filings, got, nominees, own) for k, d in _inputs(key, director)]
    if "found" in parts or (inputs and all(i == "found" for i in inputs)):
        status = "found"
    else:
        status = "error" if "error" in parts + inputs else "not_found"
    titles = [f.title for k in [key, *INPUTS.get(key, ())] for f in (filings.get(x) for x in _forms(k, own)) if f and f.title]
    return {"fact_key": key, "director": director, "status": status, "documents": list(dict.fromkeys(titles))}


def _nominees(dsn: str, meeting_id: str) -> set[str]:
    """The directors up for election at the meeting, in lower case: any of them a value may be about."""
    with transaction(dsn) as s:
        return {n.casefold() for n in vote_context.nominees(s, meeting_id)}


def _got(dsn: str, meeting_id: str) -> set[tuple[str, str]]:
    with transaction(dsn) as s:
        return {(f["fact_key"], (f["director_name"] or "").casefold()) for f in vote_store._facts(s, meeting_id) if f["grounded"]}


async def run_job(dsn: str, settings: Settings, source: EdgarDocumentSource, meeting_id: str, actor: str, role: str,
                  again: tuple[str, str | None] | None = None) -> None:  # fmt: skip
    """The search of `meeting_id`: its log ends `done` (also when nothing was found) or `failed` with the reason. It fails when neither
    the proxy statement nor the 10-K could be read; a result of the 8-K is kept all the same."""
    voting_gaps.start(dsn, meeting_id)
    target = await asyncio.to_thread(vote_lab._target, dsn, meeting_id)
    own = await asyncio.to_thread(vote_builder.filing_entries, dsn)
    asked = await asyncio.to_thread(wanted, dsn, meeting_id, again, own)
    if not asked:
        voting_gaps.finish(dsn, meeting_id)
        return
    forms = [f for f in FORMS if any(f in _forms(k, own) for k, _ in asked)]
    filings = {form: await _fetch(dsn, source, target, form) for form in forms}
    last_vote = _Filing()
    if (SUPPORT, None) in asked and (SUPPORT, "") not in await asyncio.to_thread(_got, dsn, meeting_id):
        last_vote = await _vote_on_pay(dsn, source, target, meeting_id, actor)
    read = [f for f in filings.values() if f.exists]
    open_keys = [p for p in asked if not (last_vote.exists and p[0] == SUPPORT)]
    failure = next(f.error for f in filings.values()) if open_keys and not read else None
    if failure and not last_vote.exists:
        voting_gaps.fail(dsn, meeting_id, failure)
        return
    await _read(dsn, settings, meeting_id, target.name, filings, open_keys, actor, own)
    filings["8-K"] = last_vote
    if read and all(f.asked and f.unread == f.asked for f in read):
        failure = NO_MODEL
        if not last_vote.exists:
            voting_gaps.fail(dsn, meeting_id, failure)
            return
    got = await asyncio.to_thread(_got, dsn, meeting_id)
    nominees = await asyncio.to_thread(_nominees, dsn, meeting_id)
    results = {voting_gaps.slot(k, d): _result(k, d, filings, got, nominees, own) for k, d in asked}
    documents = [{"form": form, "document_id": f.document_id, "title": f.title, "filed_at": f.filed_at.isoformat() if f.filed_at else None}
                 for form, f in filings.items() if f.exists]  # fmt: skip
    voting_gaps.record(dsn, meeting_id, results, documents)
    await asyncio.to_thread(_evaluate, dsn, meeting_id, actor, role)
    voting_gaps.fail(dsn, meeting_id, failure) if failure else voting_gaps.finish(dsn, meeting_id)


def _evaluate(dsn: str, meeting_id: str, actor: str, role: str) -> None:
    """Evaluate the meeting under the active guidelines as the user who started the search; a freeze in the meantime stops it."""
    content, version = _active(dsn)
    try:
        with transaction(dsn) as s:
            vote_store.evaluate_meeting(s, meeting_id, content, version, actor, role)
    except VoteRefused as exc:
        logger.warning("Meeting %s not evaluated after the search: %s", meeting_id, exc.message)
