"""One Research Desk turn, run in the background: pick the scope's reports and saved rows (approved reviewed values,
XBRL facts), then for each company on its own search them, have the model write an answer from its numbered sources and
check every sentence in code. One company never pushes another out of the answer."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta
from functools import partial
from pathlib import Path

from sqlalchemy import func, select, text, update

from arp.config import Settings, get_settings
from arp.core.review_state import live_rows
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db import models as m
from arp.db.company_view import risk_factors
from arp.db.documents import derive_doc_id
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.ingestion.local_files import cached_parse, parse_file_to_text_with_pages, parser_version
from arp.ingestion.outline import text_page_breaks
from arp.ingestion.xbrl import _ANNUAL_FORMS
from arp.ingestion.xbrl_models import _full_year
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, no_job_names
from arp.platform.llm.base import LLMClient
from arp.research_desk.check import DeskAnswer, DeskSubQuestions
from arp.research_desk.rows import CompanyRow, joined_answer
from arp.research_desk.uploads import registry_keys, upload_docs
from arp.retrieval.content_store_factory import content_store_for
from arp.retrieval.evidence import EvidenceRequest, Passage, Profile, find_evidence
from arp.retrieval.index import index_documents
from arp.retrieval.select_evidence import select_relevant_chunks
from arp.schemas.common import DocType, DocumentChunk, SourceDocument
from arp.storage.document_store import DocumentContentStore
from arp.storage.parsed_content_cache import ParsedContent
from arp.storage.xbrl_models import FactView
from arp.storage.xbrl_store import XbrlStore
from arp.universe import load_saved_universe_file

log = logging.getLogger(__name__)

STAGES = ("pick_sources", "split", "search", "rank", "write", "check")
SUFFIXES = {".pdf", ".docx", ".xlsx", ".xlsm", ".html", ".htm", ".txt", ".md"}
MAX_FILES = 100
PARALLEL_SEARCHES, PARALLEL_ANSWERS = 4, 6  # companies searched and written at once in one turn
QUICK_PASSAGES, THOROUGH_PASSAGES = 8, 12
MAX_SAVED_ROWS = 20
MAX_RISK_PER_COMPANY = 3
# words of the question's phrasing, and words every risk row holds (risk, factor, mitigation): they rank nothing
_GENERIC_TERMS = set(["risk", "risks", "factor", "factors", "mitigate", "mitigates", "mitigated", "mitigation", "mitigations", "10k", "which", "who", "whom", "what", "how", "why", "when", "where", "do", "does", "did", "they", "them", "their", "it", "its", "name", "names", "named", "mention", "mentions", "mentioned", "say", "says", "said", "companies", "company", "firms", "firm", "us", "about", "any", "list", "show", "tell", "me", "with", "also", "are", "is", "was", "be", "as", "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "by", "at", "from", "that", "this", "these", "those", "have", "has", "had", "can", "could", "should", "would", "will", "cite", "cites", "call", "calls", "identify", "state", "states", "describe", "describes"])
APPROVED = ("approve", "edit", "correct")
MAX_SUB_QUESTIONS = 4
HISTORY_TURNS = 5
NO_SOURCES = "I found no reports or saved data in this chat's scope."
UNREADABLE = "The reports in this chat's scope could not be read."

_SYSTEM = """You answer an analyst's question about companies using only the numbered sources given. Write short
sentences. Each sentence cites the sources it relies on, with a quote copied word for word from that source. When a
sentence states a figure you worked out, give the calculation (an id, a label and an arithmetic expression using only
numbers from the quotes and + - * / ( )), put its id in the sentence's `calculation` field, never in its text, and write
its result in the sentence. All sources belong to the one company named: answer for that company only, and make the first
sentence the whole answer in one line. If the sources do not answer the question, set `found` to false and say in one
sentence what they hold instead."""
_SPLIT = "Split the analyst's question into at most 4 short search questions, one per thing it asks about."


def company_names() -> dict[str, str]:
    """Company key (upper-cased) -> name: a company's key is its active UNIVERSE identifier, else its id."""
    return {key: name for key, (_, name) in registry_keys().items()}


def report_files(key: str) -> list[tuple[DocType, Path]]:
    """Every readable, non-dot file under `$ARP_DOCUMENTS_DIR/<key>/<doc_type>/`."""
    try:
        folder = get_settings().documents_dir / safe_id(key, label="company_id")
    except UnsafeIdentifierError:
        return []
    out = []
    for type_dir in folder.iterdir() if folder.is_dir() else ():
        if type_dir.is_dir() and type_dir.name in {d.value for d in DocType}:
            out += [(DocType(type_dir.name), f) for f in type_dir.iterdir()
                    if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in SUFFIXES]
    return out


def scope_companies(kind: str, ref: str) -> list[str]:
    """The company keys a scope item names."""
    settings = get_settings()
    if kind == "company":
        return [ref]
    if kind == "upload":
        return []  # an upload is searched by its chat only, whatever company it names
    if kind == "universe":
        # relative to runs_dir ("_universes/x.csv") or the absolute path the universe upload answers
        return [c.company_id for c in load_saved_universe_file(str(settings.runs_dir / ref), settings.runs_dir)]
    run_store = RunStore(require_dsn(settings), settings.runs_dir)
    return [c.company_id for c in run_store.load_companies(ref) or []]


def review_values(allowed: dict[str, set[str] | None] | None) -> list[dict]:
    """Approved reviewed values: items whose latest decision is approve, edit or correct. `allowed` maps an upper-cased
    company key to the run ids it may come from (None: any run); `None` reads every company's."""
    cid = m.ReviewItem.payload["company_id"].astext
    q = select(m.ReviewItem.id, m.ReviewItem.run_id, m.ReviewItem.item_key, m.ReviewItem.payload)
    q = q.where(cid.is_not(None)) if allowed is None else q.where(func.upper(cid).in_(list(allowed)))
    with transaction() as s:
        items = s.execute(q).all()
        rows: dict[int, list[dict]] = defaultdict(list)
        for i, decision, row, edited in s.execute(
            select(m.ReviewDecision.review_item_id, m.ReviewDecision.decision, m.ReviewDecision.row, m.ReviewDecision.edited_value)
            .where(m.ReviewDecision.review_item_id.in_([i.id for i in items])).order_by(m.ReviewDecision.id)):
            rows[i].append({**row, "decision": decision, "edited_value": edited})
    latest = {i: live[-1] for i, of_item in rows.items() if (live := live_rows(of_item))}
    out = []
    for item_id, run_id, item_key, p in items:
        runs = None if allowed is None else allowed[p["company_id"].upper()]
        decided = latest.get(item_id, {})
        decision = decided.get("decision")
        if (runs is not None and run_id not in runs) or decision not in APPROVED:
            continue
        field = p.get("field") or {}
        # a staged-review correction sits in the decision row's `corrected_value`, an edit in `edited_value`
        edit = decided.get("corrected_value") or decided.get("edited_value")
        value = field.get("value") if decision == "approve" else edit.get("value") if isinstance(edit, dict) else edit
        unit = (edit.get("unit") if isinstance(edit, dict) else None) or field.get("unit")
        out.append({"company_id": p["company_id"], "run_id": run_id, "item_key": item_key, "field_id": p.get("field_id"),
                    "period_end": (edit.get("period_end") if isinstance(edit, dict) else None) or p.get("period_end"),
                    "value": value, "unit": unit,
                    "decision": str(decision)})
    return out


def xbrl_facts(keys: set[str] | None) -> list[tuple[list[str], list[FactView]]]:
    """Per stored CIK fetched by one of `keys` (upper-cased; None: any): those company keys and its annual facts."""
    store = XbrlStore(get_settings().xbrl_dir)
    out = []
    for cik in store.ciks():
        ids = [i for i in store.company_ids(cik) if keys is None or i.upper() in keys]
        if ids:
            out.append((ids, _annual_facts(store, cik)))
    return out


def _annual_facts(store: XbrlStore, cik10: str) -> list[FactView]:
    """A company's annual facts (10-K or ESEF, FY, a full-year duration or an instant), newest period first."""
    labels = {f"{c.taxonomy}:{c.concept}": c.label for c in store.read_catalog(cik10)}
    facts = [FactView(**r.model_dump(), label=labels.get(r.tag_id)) for r in store.read_facts(cik10)
             if (r.form in _ANNUAL_FORMS or r.form == "ESEF") and r.fiscal_period == "FY"
             and _full_year({"start": r.period_start, "end": r.period_end})]
    facts.sort(key=lambda f: f.period_end, reverse=True)
    return facts


def _line(*parts: tuple) -> str:
    """Parts joined by ` · `, the words of a part by spaces; an absent word or part leaves its space out."""
    words = [" ".join(_plain(w) for w in p if w not in (None, "")) for p in parts]
    return " · ".join(w for w in words if w)


def _plain(v) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _field_labels(run_store: RunStore, run_id: str) -> dict[str, str]:
    """{field_id: label} of the schema the run used; a yes/no field is labelled with its question, others by name."""
    schema = run_store.get_input(run_id, "schema") or {}
    return {f["field_id"]: (f.get("data_type") == "boolean" and f.get("description")) or f["name"]
            for f in schema.get("fields", [])}


def _saved_sources(pairs: list[tuple[str, str | None]], question: str) -> list[dict]:
    """The scope's saved rows as sources (without `n`), the best `MAX_SAVED_ROWS` for the question."""
    allowed: dict[str, set[str] | None] = {}
    for key, run in pairs:  # a company or universe item allows any run; a run item only its own
        if run is None:
            allowed[key.upper()] = None
        elif allowed.get(key.upper(), set()) is not None:
            allowed.setdefault(key.upper(), set()).add(run)
    names = company_names()
    rows = []
    values = [v for v in review_values(allowed) if v["value"] not in (None, "")]
    settings = get_settings()
    run_store = RunStore(require_dsn(settings), settings.runs_dir)
    labels = {run: _field_labels(run_store, run) for run in {v["run_id"] for v in values}}
    for v in values:
        name = names.get(v["company_id"].upper(), v["company_id"])
        value = (v["value"], v["unit"]) if not isinstance(v["value"], bool) else ("Yes" if v["value"] else "No",)
        text = _line((name,), (labels[v["run_id"]].get(v["field_id"], v["field_id"]),), (v["period_end"],), value,
                     (f"reviewed value, run {v['run_id']}",))
        rows.append({"kind": "review_value", **v, "company_name": name, "text": text, "used": False})
    for ids, facts in xbrl_facts(set(allowed)):
        for f in facts:
            # the filing's own `fiscal_year` is the same for the three years a 10-K reports: the year comes from the period end
            text = _line((f.label or f.concept,), (f"FY{f.period_end[:4]}" if f.period_end else None, f.fiscal_period),
                         (f.value, f.unit), (f"XBRL fact, {f.form}", f"filed {f.filed}" if f.filed else None))
            rows.append({"kind": "xbrl_fact", "company_id": ids[0], "cik": f.cik, "concept": f.concept, "label": f.label,
                         "fiscal_year": f.fiscal_year, "fiscal_period": f.fiscal_period, "period_end": f.period_end,
                         "value": f.value, "unit": f.unit, "form": f.form, "filed": f.filed, "text": text,
                         "used": False})
    # the BM25 index cache is keyed by chunk ids: an id names its text
    chunks = [DocumentChunk(chunk_id=f"{i}:{hashlib.sha256(r['text'].encode()).hexdigest()}", doc_id="saved", company_id=r["company_id"], doc_type=DocType.OTHER,
                            text=r["text"], char_start=0, char_end=len(r["text"])) for i, r in enumerate(rows)]
    picked = select_relevant_chunks(chunks, question.split(), max_chunks=MAX_SAVED_ROWS, require_hit=True,
                                    fallback_to_all=False)
    return [rows[int(c.chunk_id.split(":")[0])] for c in picked]


def _key_ids(s, only: list | None = None) -> list[tuple[str, object]]:
    """(company key upper-cased, company id) of every company, or of those whose id is in `only`."""
    q = select(m.Company.id, m.CompanyIdentifier.value).outerjoin(
        m.CompanyIdentifier, (m.CompanyIdentifier.company_id == m.Company.id)
        & (m.CompanyIdentifier.scheme == str(m.IdScheme.UNIVERSE)) & m.CompanyIdentifier.valid_to.is_(None))
    if only is not None:
        q = q.where(m.Company.id.in_(only))
    return [((value or str(cid)).upper(), cid) for cid, value in s.execute(q)]


def risk_counts() -> dict[str, int]:
    """Company key (upper-cased) -> its current 10-K risk factors of the newest period (companies without: absent)."""
    f = m.CompanyFact
    cur = [f.field_id == "risk_factor", f.valid_to.is_(None)]
    newest = select(f.company_id, func.max(f.period_end).label("pe")).where(*cur).group_by(f.company_id).subquery()
    q = (select(f.company_id, func.count(f.id)).join(newest, (newest.c.company_id == f.company_id) & (newest.c.pe == f.period_end))
         .where(*cur).group_by(f.company_id))
    with transaction() as s:
        counts = dict(s.execute(q).all())
        return {key: counts[cid] for key, cid in _key_ids(s, list(counts))}


def _risk_rows(keys: list[str]) -> list[dict]:
    """Every current 10-K risk of the scope's companies as a source row (without `n`), one row per risk."""
    wanted = {k.upper() for k in keys}
    names = company_names()
    rows = []
    with transaction() as s:
        for key, cid in _key_ids(s):
            if key not in wanted:
                continue
            view = risk_factors(s, cid)
            if view.filing is None:
                continue
            name = names.get(key, key)
            for r in view.risks:
                text = _line((name,), ("10-K", view.filing.period_end), ("risk", r.risk_id), ("theme", r.theme),
                             (r.category,), ("Risk factor:", r.heading), *[("Mitigation:", x.quote) for x in r.mitigations])
                rows.append({"kind": "risk_factor", "company_id": key, "company_name": name, "risk_id": r.risk_id,
                             "theme": r.theme, "category": r.category, "period_end": str(view.filing.period_end),
                             "filing_title": view.filing.title, "source_url": view.filing.source_url, "text": text,
                             "used": False})
    return rows


def _risk_sources(keys: list[str], question: str) -> list[dict]:
    """The risks that best match the question: at most `MAX_RISK_PER_COMPANY` per company."""
    rows = _risk_rows(keys)
    chunks = [DocumentChunk(chunk_id=f"{i}:{hashlib.sha256(r['text'].encode()).hexdigest()}", doc_id="risk", company_id=r["company_id"],
                            doc_type=DocType.OTHER, text=r["text"], char_start=0, char_end=len(r["text"])) for i, r in enumerate(rows)]
    words = [w for w in re.findall(r"\w+", question) if w.lower() not in _GENERIC_TERMS]
    seen = [set(re.findall(r"\w+", r["text"].lower())) for r in rows]
    # a word in more than a quarter of the rows (companies, they, how ...) ranks nothing
    terms = [w for w in words if sum(w.lower() in t for t in seen) <= max(3, len(rows) // 4)] or words
    if not terms:  # a question of phrasing words only: no keyword to rank by
        return []
    picked = select_relevant_chunks(chunks, terms, max_chunks=len(chunks), require_hit=True, fallback_to_all=False) if chunks else []
    per_company: dict[str, int] = {}
    out = []
    for c in picked:
        row = rows[int(c.chunk_id.split(":")[0])]
        if per_company.get(row["company_id"], 0) < MAX_RISK_PER_COMPANY:
            per_company[row["company_id"]] = per_company.get(row["company_id"], 0) + 1
            out.append(row)
    return out


def fail_turn(turn_id: int) -> None:
    """The turn's job ended without recording it (timeout, lost worker): a still `running` turn fails."""
    with transaction() as s:
        s.execute(update(m.DeskTurn).where(m.DeskTurn.id == turn_id, m.DeskTurn.status == "running")
                  .values(status="failed", error="interrupted", finished_at=func.now()))


def sweep(dsn: str) -> int:
    """`running` turns started more than `ORPHAN_AFTER_MINUTES` ago that no `desk_turn` job names: failed."""
    del dsn  # the session below is the app's
    with transaction() as s:
        return s.execute(update(m.DeskTurn).where(
            m.DeskTurn.status == "running", m.DeskTurn.created_at < func.now() - timedelta(minutes=ORPHAN_AFTER_MINUTES),
            text(no_job_names("desk_turn", "turn_id", "desk_turns.id"))).values(
            status="failed", error="interrupted", finished_at=func.now())).rowcount


def _save(turn_id: int, **values) -> None:
    """Writes onto a `running` turn only, bumping `updated_at`."""
    with transaction() as s:
        s.execute(update(m.DeskTurn).where(m.DeskTurn.id == turn_id, m.DeskTurn.status == "running")
                  .values(**values, updated_at=func.now()))


def _read_report(store: DocumentContentStore, path: Path, settings: Settings) -> tuple[ParsedContent, str]:
    """The report's text and the parser version it was read with. A PDF the app has not parsed yet is read with the text
    reader: docling takes minutes per report, and every company would wait for it. Once parsed, that parse is used."""
    if path.suffix.lower() == ".pdf" and store.lookup(store.content_key_for_file(path), parser_version(settings)) is None:
        settings = settings.model_copy(update={"pdf_parser": "text"})
    parsed = cached_parse(store, path, partial(parse_file_to_text_with_pages, settings=settings), settings)
    return parsed, parser_version(settings)  # read after the parse: a failed docling run falls back to pypdf


def _pick_sources(keys: list[str]) -> tuple[dict[str, SourceDocument], set[str]]:
    """The scope's report files, parsed and indexed (a document already in the index is skipped), by `doc_id`, and the
    companies of whose files at least one could not be read. Over `MAX_FILES`, every company keeps its newest files."""
    settings = get_settings()
    store = content_store_for(settings)
    ranked = []
    for key in keys:
        newest = sorted(report_files(key), key=lambda x: x[1].stat().st_mtime, reverse=True)
        ranked += [(i, key, doc_type, path) for i, (doc_type, path) in enumerate(newest)]
    docs, unreadable = {}, set()
    for _, key, doc_type, path in sorted(ranked, key=lambda x: x[0])[:MAX_FILES]:
        try:
            parsed, version = _read_report(store, path, settings)
        except Exception:  # noqa: BLE001 -- each parser has its own errors; the other companies still get their answer
            log.exception("Reading %s for the Research Desk failed", path)
            unreadable.add(key)
            continue
        if not parsed.full_text.strip():  # a scan without text
            unreadable.add(key)
            continue
        # an HTML report has no pages: numbered text pages stand in, as in the document index
        page_breaks = parsed.page_breaks or (text_page_breaks(parsed.full_text) if path.suffix.lower() in (".htm", ".html", ".xhtml") else [])
        doc = SourceDocument(
            doc_id=derive_doc_id(key, doc_type.value, parsed.content_key), company_id=key, doc_type=doc_type,
            title=path.name, local_path=str(path), full_text=parsed.full_text, page_breaks=page_breaks,
            table_spans=parsed.table_spans, content_key=parsed.content_key,
            parser_version=version)
        docs[doc.doc_id] = doc
    # no vectors here: embedding one new report takes minutes, and every company would wait for it. A report without
    # vectors is searched by its words.
    index_documents(list(docs.values()), settings, embed=False)
    return docs, unreadable


def _search(docs: dict[str, SourceDocument], questions: list[str], thorough: bool) -> tuple[list[list[Passage]], int, bool]:
    """One `find_evidence` call per question: the passages of each, how many chunks matched in all, whether any was reranked."""
    settings = get_settings()
    versions = {d.doc_id: d.parser_version or "none" for d in docs.values()}  # how index_documents keys a document without one
    packages = [find_evidence(EvidenceRequest(
        doc_ids=list(docs), parser_versions=versions, query=q, profile=_profile(thorough, settings),
        k=THOROUGH_PASSAGES if thorough else QUICK_PASSAGES), settings) for q in questions]
    return ([p.passages for p in packages], sum(p.candidates for p in packages),
            any("rerank" in p.stages for p in packages))


def _profile(thorough: bool, settings: Settings) -> Profile | None:
    """A thorough turn reranks when `rerank_enabled` is on; a quick one never reranks, whatever the profile."""
    if thorough and settings.rerank_enabled:
        return "rerank"
    if settings.evidence_profile == "rerank":
        return "lean"
    return None  # the configured profile


def _own_text(answer: dict, row: CompanyRow) -> str:
    """What an earlier answer said about this row's company; an answer from before there was one per company, in full."""
    sentences = answer.get("sentences", [])
    if "companies" in answer:
        own = {n for r in answer["companies"] if (r["company_id"], r["upload_id"]) == (row.company_id, row.upload_id) for n in r["sentences"]}
        sentences = [s for s in sentences if s["n"] in own]
    return " ".join(s["text"] for s in sentences)


def _prompt(question: str, row: CompanyRow, history: list[tuple[str, dict]]) -> str:
    parts = [f"Question: {question}", f"Company: {row.name}"]
    if history:
        parts.append("Earlier in this chat:\n" + "\n".join(f"Q: {q}\nA: {_own_text(a, row)}" for q, a in history))
    parts.append("Sources:\n" + "\n".join(f"[{s['n']}] {s['text']}" for s in row.sources))
    return "\n\n".join(parts)


def _round_robin_passages(lists: list[list]) -> list:
    merged = {}
    for i in range(max(len(p) for p in lists)):  # round-robin across the sub-questions' lists
        for picked in lists:
            if i < len(picked):
                merged.setdefault(picked[i].chunk_id, picked[i])
    return list(merged.values())[:THOROUGH_PASSAGES]


def _merge_windows(passages: list[Passage]) -> list[Passage]:
    """Passages whose context windows overlap in one document become one source over all their windows, so the model does
    not read the same text twice. The best-ranked passage of each group keeps its place, chunk and page."""
    kept: list[Passage] = []
    for p in passages:
        lo, hi, group = p.context_char_start, p.context_char_end, set()
        while more := {i for i, k in enumerate(kept) if i not in group and k.doc_id == p.doc_id
                       and lo < k.context_char_end and k.context_char_start < hi}:
            group |= more  # a widened window can reach a window it did not touch before
            lo = min([lo, *(kept[i].context_char_start for i in more)])
            hi = max([hi, *(kept[i].context_char_end for i in more)])
        if not group:
            kept.append(p)
            continue
        first = min(group)
        kept[first] = kept[first].model_copy(update={"context_char_start": lo, "context_char_end": hi})
        kept = [k for i, k in enumerate(kept) if i == first or i not in group]
    return kept


def _add_sources(row: CompanyRow, passages: list[Passage], first: int) -> None:
    """Gives the row its passages and saved rows as sources, numbered from `first`."""
    kind = {"kind": "report"} if row.upload_id is None else {"kind": "upload", "upload_id": row.upload_id}
    for n, c in enumerate(passages, first):
        doc = row.docs[c.doc_id]
        row.sources.append({
            "n": n, **kind, "company_id": row.company_id, "company_name": row.company_name,
            "filename": doc.title, "doc_type": doc.doc_type.value, "chunk_id": c.chunk_id,
            "text": doc.full_text[c.context_char_start:c.context_char_end],  # the passage with the text around it, as the model reads it
            "page": c.page, "scores": c.scores.model_dump(exclude_none=True),
            "used": False,
        })
        row.offsets[n] = (doc.page_breaks, c.context_char_start)
    row.sources += [{"n": n, **r} for n, r in enumerate(row.saved, first + len(passages))]


def _rows(pairs: list[tuple[str, str | None]], upload_ids: list[int], question: str) -> list[CompanyRow]:
    """A row per company of the scope, then one per uploaded report, each with its documents and saved rows. A row with
    nothing to read already has its final status."""
    names = company_names()
    keys = list(dict.fromkeys(k for k, _ in pairs))
    docs, unreadable = _pick_sources(keys)
    risks = _risk_sources(keys, question)
    with_risks = risk_counts()
    rows = []
    for key in keys:
        row = CompanyRow(key, names.get(key.upper(), key), docs={i: d for i, d in docs.items() if d.company_id == key})
        row.saved = _saved_sources([p for p in pairs if p[0] == key], question)
        row.saved += [r for r in risks if r["company_id"] == key.upper()]
        if not row.docs and not row.saved:
            row.status = "unreadable" if key in unreadable else "not_found" if key.upper() in with_risks else "no_report"
        rows.append(row)
    uploaded, labels = upload_docs(upload_ids)
    for doc_id, doc in uploaded.items():
        label = labels[doc_id]
        rows.append(CompanyRow(label["company_id"], label["company_name"], upload_id=label["upload_id"], docs={doc_id: doc}))
    return rows


async def _gather(limit: int, work: list[Callable[[], Awaitable]]) -> list:
    """The results of `work` in its order, at most `limit` running at once."""
    slots = asyncio.Semaphore(limit)

    async def run(job: Callable[[], Awaitable]):
        async with slots:
            return await job()

    return await asyncio.gather(*(run(job) for job in work))


class _Progress:
    """The turn's stage records: each step is written onto the turn as it starts and ends, for the event stream."""

    def __init__(self, turn_id: int, stages: list[dict]) -> None:
        self.turn_id, self.stages = turn_id, {x["name"]: x for x in stages}
        self.current: str | None = None
        self.started = 0.0

    def save(self, **values) -> None:
        _save(self.turn_id, stages=list(self.stages.values()), **values)

    def start(self, name: str) -> None:
        self.current, self.started = name, time.monotonic()
        self.stages[name]["status"] = "running"
        self.save()

    def show(self, detail: dict) -> None:
        self.stages[self.current]["detail"] = detail
        self.save()

    def done(self, detail: dict) -> None:
        self.stages[self.current].update(status="done", ms=int((time.monotonic() - self.started) * 1000), detail=detail)
        self.current = None
        self.save()

    def skip(self, *names: str) -> None:
        for name in names:
            self.stages[name]["status"] = "skipped"

    def fail(self, error: str) -> None:
        if self.current:
            self.stages[self.current]["status"] = "failed"
        self.save(status="failed", error=error, finished_at=func.now())


async def _model(llm: LLMClient, output_model, system: str, prompt: str):
    try:
        return (await llm.complete_structured(system=system, prompt=prompt, output_model=output_model))[0]
    except Exception as exc:  # noqa: BLE001 -- any model failure fails the turn, or its company, with its reason
        raise RuntimeError(f"The model call failed: {exc}") from exc


def _finish_empty(progress: _Progress, rows: list[CompanyRow]) -> None:
    """No company of the scope has anything to read: the turn says so without a model call."""
    check = {"found": 0, "calculated": 0, "to_check": 1}
    nothing = {"n": 1, "text": UNREADABLE if any(r.status == "unreadable" for r in rows) else NO_SOURCES, "status": "to_check", "citations": [], "calculation": None}
    progress.skip("split", "search", "rank", "write")
    progress.stages["check"].update(status="done", ms=0, detail=check)
    progress.save(answer={**joined_answer(rows), "sentences": [nothing], "check": check}, status="done", finished_at=func.now())


async def _find_sources(progress: _Progress, rows: list[CompanyRow], questions: list[str], thorough: bool) -> list[dict]:
    """Searches each row's own documents, so every company gets its own passages; numbers all sources through."""
    progress.start("search")
    with_docs = [r for r in rows if r.docs]
    found = await _gather(PARALLEL_SEARCHES, [partial(asyncio.to_thread, _search, r.docs, questions, thorough) for r in with_docs])
    progress.done({"matched": sum(matched for _, matched, _ in found),
                   "kept": sum(len({c.chunk_id for picked in lists for c in picked}) for lists, _, _ in found)})
    if thorough:
        progress.start("rank")
        picked = [_round_robin_passages(lists) for lists, _, _ in found]
        progress.done({"passages": sum(map(len, picked)), "reranked": any(reranked for _, _, reranked in found)})
    else:
        progress.skip("rank")
        picked = [lists[0] for lists, _, _ in found]
    passages = {id(r): _merge_windows(p) for r, p in zip(with_docs, picked, strict=True)}
    sources: list[dict] = []
    for row in rows:
        _add_sources(row, passages.get(id(row), []), len(sources) + 1)
        sources += row.sources
    return sources


async def _write_answers(progress: _Progress, rows: list[CompanyRow], ask: Callable[[CompanyRow], Awaitable[DeskAnswer]]) -> None:
    """One model call per row; a row's answer shows as soon as it is there. A failed call fails its row only, and the
    turn when every call failed."""
    readable = [r for r in rows if r.status == "reading"]

    async def write(row: CompanyRow) -> None:
        try:
            row.take(await ask(row))
        except RuntimeError as exc:
            row.status, row.error = "failed", str(exc)
        progress.show({"companies": [r.as_dict() for r in rows]})

    progress.start("write")
    progress.show({"companies": [r.as_dict() for r in rows]})
    await _gather(PARALLEL_ANSWERS, [partial(write, r) for r in readable])
    if all(r.status == "failed" for r in readable):
        raise RuntimeError(readable[0].error)
    progress.done({"calculations": sum(len(r.checked["calculations"]) for r in readable if r.checked),
                   "companies": [r.as_dict() for r in rows]})  # the page shows these until it has read the finished answer


def _mark_cited(answer: dict, sources: list[dict]) -> None:
    """Names each citation's source kind and marks the sources a sentence cites as used."""
    kinds = {s["n"]: s["kind"] for s in sources}
    citations = [c for s in answer["sentences"] for c in s["citations"]]
    for c in citations:
        c["source_kind"] = kinds.get(c["source"])
    cited = {c["source"] for c in citations}
    for s in sources:
        s["used"] = s["n"] in cited


async def run_turn(turn_id: int, llm: LLMClient) -> None:
    with transaction() as s:
        t = s.get(m.DeskTurn, turn_id)
        chat_id, question, thorough, progress = t.chat_id, t.question, t.mode == "thorough", _Progress(turn_id, t.stages)
        scope = s.execute(select(m.DeskScope.kind, m.DeskScope.ref).where(m.DeskScope.chat_id == chat_id)
                          .order_by(m.DeskScope.id)).all()
        history = s.execute(select(m.DeskTurn.question, m.DeskTurn.answer).where(
            m.DeskTurn.chat_id == chat_id, m.DeskTurn.status == "done", m.DeskTurn.id != turn_id)
            .order_by(m.DeskTurn.id.desc()).limit(HISTORY_TURNS)).all()[::-1]
    earlier = [(q, a or {}) for q, a in history]
    try:
        progress.start("pick_sources")
        pairs = [(k, ref if kind == "run" else None) for kind, ref in scope for k in scope_companies(kind, ref)]
        rows = await asyncio.to_thread(_rows, pairs, [int(ref) for kind, ref in scope if kind == "upload"], question)
        progress.done({"companies": sum(r.upload_id is None for r in rows), "documents": sum(len(r.docs) for r in rows),
                       "saved_rows": sum(len(r.saved) for r in rows)})
        readable = [r for r in rows if r.status == "reading"]
        if not readable:
            _finish_empty(progress, rows)
            return

        questions = [question]
        if thorough:
            progress.start("split")
            out = await _model(llm, DeskSubQuestions, _SPLIT, question)
            questions = [q for q in out.questions if q.strip()][:MAX_SUB_QUESTIONS] or [question]
            progress.done({"questions": questions})
        else:
            progress.skip("split")

        sources = await _find_sources(progress, readable, questions, thorough)
        progress.save(sources=sources)
        await _write_answers(progress, rows, lambda row: _model(
            llm, DeskAnswer, _SYSTEM, _prompt(question, row, earlier)))

        progress.start("check")
        answer = joined_answer(rows)
        _mark_cited(answer, sources)
        progress.done(answer["check"])
        progress.save(answer=answer, sources=sources, status="done", finished_at=func.now())
    except Exception as exc:  # noqa: BLE001 -- nobody awaits the task: the turn records why it failed
        log.exception("Research Desk turn %s failed", turn_id)
        progress.fail(str(exc))
