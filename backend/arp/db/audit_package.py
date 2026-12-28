"""The audit package (spec audit-package, slice 1): one ZIP that shows where a value came from. It owns the reads
(observation, citations, model calls, human decisions, document hashes), the `package.json` document and the ZIP;
`audit_package_html.py` owns the page. Everything is read at request time; nothing new is stored."""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.audit_package_html import render_html
from arp.db.postgres_models import DocumentChunkModel
from arp.db.strata_dataset import shown_json, shown_source
from arp.db.trace_models import ModelCall, ModelCallChunk, RunAttempt

PACKAGE_VERSION = 2
MAX_RUN_CALLS = 5000  # about 200 MB of prompt text at 20-40 KB a call; streaming is the follow-up if runs near it

_OBSERVATION_COLUMNS = (
    "id", "company_id", "field_id", "field_version", "source_kind", "run_id", "load_id", "period_start", "period_end",
    "basis", "value", "value_state", "unit", "canonical_value", "canonical_unit", "scale_applied", "fx_rate",
    "fx_rate_ref", "qualifiers", "confidence", "checks", "route", "method", "created_at")
_FACT_COLUMNS = ("id", "status", "valid_from", "valid_to", "superseded_by", "decision_id")
_CITATION_COLUMNS = (
    "id", "doc_id", "content_key", "page", "sheet", "location", "quote", "span_text", "char_start", "char_end",
    "table_ref", "passage_id", "grounded", "match_method", "match_score", "role")
_DECISION_COLUMNS = ("id", "decision", "reviewer", "user_id", "role", "comment", "edited_value", "decided_at")
_COSIGN_COLUMNS = ("id", "reviewer", "user_id", "role", "decided_at")
_CALL_COLUMNS = (
    "call_id", "run_id", "attempt_no", "company_key", "company_id", "field_id", "field_ids", "stage", "role", "provider",
    "model", "model_revision", "configured_model", "prompt_version", "system", "prompt", "answer", "input_tokens",
    "output_tokens", "cache_read_tokens", "cache_creation_tokens", "cost_usd", "seconds", "error", "fallback_from",
    "retry_no", "created_at")
_CALL_COMPANY = func.coalesce(ModelCall.company_id, m.RunCompany.company_id)
_ATTEMPT_COLUMNS = ("attempt_no", "started_at", "ended_at", "status", "principal")
_DOCUMENT_COLUMNS = ("doc_id", "title", "doc_type", "published_at", "source_url", "content_key")


class PackageError(Exception):
    """A package that cannot be built; the router answers with `status_code` and the message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code


@dataclass(frozen=True)
class _Scope:
    """What one package covers: the observations selected by `where`, and how `package.json` names that scope."""

    where: object  # a clause on FieldObservation
    as_dict: dict


def observation_package(session: Session, observation_id: int, user: Principal) -> bytes:
    obs = session.get(m.FieldObservation, observation_id)
    if obs is None:
        raise PackageError(404, "Observation not found")
    scope = _Scope(m.FieldObservation.id == observation_id, {"kind": "observation", "observation_id": observation_id})
    return _zip(_package(session, scope, user, run_id=obs.run_id, calls_of_run=False))


def run_package(session: Session, run_id: str, user: Principal) -> bytes:
    if session.get(m.Run, run_id) is None:
        raise PackageError(404, "Run not found")
    n = session.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.run_id == run_id))
    if n > MAX_RUN_CALLS:
        raise PackageError(413, f"Run too large for one audit package: {n} model calls (limit {MAX_RUN_CALLS})")
    scope = _Scope(m.FieldObservation.run_id == run_id, {"kind": "run", "run_id": run_id})
    return _zip(_package(session, scope, user, run_id=run_id, calls_of_run=True))


def _package(session: Session, scope: _Scope, user: Principal, *, run_id: str | None, calls_of_run: bool) -> dict:
    observations = session.scalars(select(m.FieldObservation).where(scope.where).order_by(m.FieldObservation.id)).all()
    only = None if calls_of_run else observations[0]  # one observation: only its company's calls on its field
    links = _links(session, select(m.FieldObservation.id).where(scope.where))
    run_calls = _calls(session, run_id, only) if run_id else []
    entries = _observation_entries(session, scope, observations, run_calls, links)
    # a value taken over from an earlier run links that run's calls
    others = {link.call_id for own in links.values() for link in own} - {c["call_id"] for c in run_calls}
    calls = sorted([*run_calls, *_calls_where(session, ModelCall.call_id.in_(others))], key=lambda c: c["call_id"])
    sent = {call_id for e in entries for call_id in e["model_call_ids"]}
    in_scope = calls if calls_of_run else [c for c in calls if c["call_id"] in sent]
    return {
        "package_version": PACKAGE_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "generated_by": {"user_id": user.user_id, "name": user.name, "role": user.role},
        "scope": scope.as_dict,
        "run": _run(session, run_id),
        "observations": entries,
        "model_calls": [{k: v for k, v in c.items() if k != "owner"} for c in in_scope],
        "documents": _documents(session, select(m.FieldObservation.id).where(scope.where)),
    }


def _links(session: Session, ids) -> dict[int, list[m.ObservationCall]]:
    link = m.ObservationCall
    return _group(session.scalars(select(link).where(link.observation_id.in_(ids)).order_by(link.call_id)), "observation_id")


def _observation_entries(
    session: Session, scope: _Scope, observations: list, run_calls: list[dict], links: dict[int, list[m.ObservationCall]],
) -> list[dict]:
    ids = select(m.FieldObservation.id).where(scope.where)
    companies = {c.id: c.name for c in session.scalars(
        select(m.Company).where(m.Company.id.in_(select(m.FieldObservation.company_id).where(scope.where))))}
    facts = _group(session.scalars(select(m.CompanyFact).where(m.CompanyFact.observation_id.in_(ids))
                                   .order_by(m.CompanyFact.id)), "observation_id")
    citations = _citations(session, ids)
    approvals, cosigns = _reviews(session, ids)
    loads = _loads(session, observations)
    by_company_field = _calls_by_company_field(run_calls)
    entries = []
    for o in observations:
        linked = [{"call_id": link.call_id, "role": link.role, "model": link.model, "error": None} for link in links[o.id]]
        own_calls = linked or by_company_field.get((o.company_id, o.field_id), [])
        entries.append({
            **_row(o, _OBSERVATION_COLUMNS),
            "company": {"id": str(o.company_id), "name": companies[o.company_id]},
            "facts": [_row(f, _FACT_COLUMNS) for f in facts[o.id]],
            "citations": citations[o.id],
            "model_call_ids": [c["call_id"] for c in own_calls],
            "calls_linked_by": "id" if linked else "match",
            "model_diversity": _model_diversity(o, own_calls),
            "approvals": approvals[o.id],
            "cosigns": cosigns[o.id],
            "load": loads.get(o.load_id),
        })
    return entries


def _plain(value):
    """A column value as JSON holds it: dates as ISO text, decimals and UUIDs as strings."""
    if isinstance(value, datetime | date):
        return value.isoformat()
    if value is None or isinstance(value, bool | int | float | str | list | dict):
        return value
    return str(value)


def _row(obj, columns: tuple[str, ...]) -> dict:
    return {c: _plain(getattr(obj, c)) for c in columns}


def _group(rows, key: str) -> dict[int, list]:
    out: dict[int, list] = defaultdict(list)
    for r in rows:
        out[getattr(r, key)].append(r)
    return out


def _citations(session: Session, ids) -> dict[int, list[dict]]:
    """Each citation with the parser and chunker version of the chunk its `passage_id` names (null when it has none)."""
    rows = session.execute(
        select(m.ValueCitation, DocumentChunkModel.parser_version, DocumentChunkModel.chunker_version)
        .outerjoin(DocumentChunkModel, DocumentChunkModel.chunk_id == m.ValueCitation.passage_id)
        .where(m.ValueCitation.observation_id.in_(ids)).order_by(m.ValueCitation.id))
    out: dict[int, list[dict]] = defaultdict(list)
    for c, parser, chunker in rows:
        out[c.observation_id].append({**_row(c, _CITATION_COLUMNS), "parser_version": parser, "chunker_version": chunker})
    return out


def _reviews(session: Session, ids) -> tuple[dict[int, list[dict]], dict[int, list[dict]]]:
    """Human decisions (through the review item and through the fact's `decision_id`, once each) and cosigns."""
    item_link = m.ReviewItemObservation
    pairs = [*session.execute(
        select(item_link.observation_id, m.ReviewDecision)
        .join(m.ReviewDecision, m.ReviewDecision.review_item_id == item_link.review_item_id)
        .where(item_link.observation_id.in_(ids))),
        *session.execute(
        select(m.CompanyFact.observation_id, m.ReviewDecision)
        .join(m.ReviewDecision, m.ReviewDecision.id == m.CompanyFact.decision_id)
        .where(m.CompanyFact.observation_id.in_(ids)))]
    decisions = {(obs_id, d.id): d for obs_id, d in pairs}
    approvals = _ordered(decisions, _DECISION_COLUMNS)
    signed = {(obs_id, c.id): c for obs_id, c in session.execute(
        select(item_link.observation_id, m.ReviewCosign)
        .join(m.ReviewCosign, m.ReviewCosign.review_item_id == item_link.review_item_id)
        .where(item_link.observation_id.in_(ids)))}
    return approvals, _ordered(signed, _COSIGN_COLUMNS)


def _ordered(by_key: dict[tuple[int, int], object], columns: tuple[str, ...]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = defaultdict(list)
    for (obs_id, _), row in sorted(by_key.items(), key=lambda kv: (kv[1].decided_at, kv[1].id)):
        out[obs_id].append(_row(row, columns))
    return out


def _loads(session: Session, observations: list) -> dict[int, dict]:
    load_ids = {o.load_id for o in observations if o.load_id is not None}
    if not load_ids:
        return {}
    rows = session.execute(
        select(m.SourceLoad.load_id, m.DataSource.slug, m.DataSource.name, m.SourceLoad.fetched_at)
        .join(m.SourceLoad, m.SourceLoad.source_id == m.DataSource.source_id)
        .where(m.SourceLoad.load_id.in_(load_ids)))
    return {load_id: {"source_name": shown_source(slug, name), "fetched_at": fetched.isoformat()}
            for load_id, slug, name, fetched in rows}


def _calls(session: Session, run_id: str, only: m.FieldObservation | None) -> list[dict]:
    """The run's model calls, ascending by id, with their chunks and the hashes of the texts sent. `only` narrows them
    to the calls that cover that observation's field and company. A call without `company_id` gets its company from
    the run's own list."""
    where = ModelCall.run_id == run_id
    if only is not None:
        where = where & (only.company_id == _CALL_COMPANY) & or_(
            ModelCall.field_id == only.field_id, ModelCall.field_ids.contains([only.field_id]))
    return _calls_where(session, where)


def _calls_where(session: Session, where) -> list[dict]:
    query = (select(ModelCall, _CALL_COMPANY)
             .outerjoin(m.RunCompany, ModelCall.company_id.is_(None) & (m.RunCompany.run_id == ModelCall.run_id)
                        & (m.RunCompany.ref["company_id"].astext == ModelCall.company_key))
             .where(where).order_by(ModelCall.call_id))
    rows = session.execute(query).all()
    chunks: dict[int, list[dict]] = defaultdict(list)
    call_ids = [call.call_id for call, _ in rows]
    for c in session.scalars(select(ModelCallChunk).where(ModelCallChunk.call_id.in_(call_ids))
                             .order_by(ModelCallChunk.call_id, ModelCallChunk.rank)):
        chunks[c.call_id].append({"chunk_id": c.chunk_id, "rank": c.rank, "sent": c.sent})
    return [{
        **_row(call, _CALL_COLUMNS), "owner": owner,
        "system_sha256": _sha(call.system.encode("utf-8")), "prompt_sha256": _sha(call.prompt.encode("utf-8")),
        "chunks": chunks[call.call_id],
    } for call, owner in rows]


def _calls_by_company_field(calls: list[dict]) -> dict[tuple, list[dict]]:
    """A call belongs to an observation of its company whose field is the call's `field_id` or one of its `field_ids`."""
    out: dict[tuple, list[dict]] = defaultdict(list)
    for c in calls:
        for field in {c["field_id"], *c["field_ids"]} - {None}:
            out[(c["owner"], field)].append(c)
    return out


def _model_diversity(obs: m.FieldObservation, calls: list[dict]) -> dict:
    def models(role: str) -> list[str]:
        return sorted({c["model"] for c in calls if c["role"] == role and c["error"] is None})

    checks = obs.checks if isinstance(obs.checks, list) else []
    check = next((c for c in checks if isinstance(c, dict) and c.get("check_id") == "model_diversity"), None)
    return {"extractor_models": models("extractor"), "verifier_models": models("verifier"), "check": check}


def _run(session: Session, run_id: str | None) -> dict | None:
    run = session.get(m.Run, run_id) if run_id else None
    if run is None:
        return None
    attempts = session.scalars(select(RunAttempt).where(RunAttempt.run_id == run_id).order_by(RunAttempt.attempt_no))
    return {**_row(run, ("run_id", "run_type", "status", "model", "verifier_model", "created_at")),
            "attempts": [_row(a, _ATTEMPT_COLUMNS) for a in attempts]}


def _documents(session: Session, ids) -> list[dict]:
    cited = select(m.ValueCitation.doc_id).where(m.ValueCitation.observation_id.in_(ids))
    docs = session.scalars(select(m.Document).where(m.Document.doc_id.in_(cited)).order_by(m.Document.doc_id))
    out = []
    for d in docs:
        source, digest = _original_bytes_hash(d)
        out.append({**_row(d, _DOCUMENT_COLUMNS), "bytes_source": source, "document_sha256": digest,
                    "matches_content_key": None if digest is None else digest == d.content_key})
    return out


def _original_bytes_hash(doc: m.Document) -> tuple[str | None, str | None]:
    """Where the document's original bytes were read (first readable of storage_uri, blob store, local_path) and
    their sha256. The paths themselves never reach the package: they are server paths."""
    blob = Path(get_settings().blob_store_dir) / doc.content_key[:2] / doc.content_key
    uri = Path(doc.storage_uri.removeprefix("file://")) if (doc.storage_uri or "").startswith("file://") else None
    candidates = [("storage_uri", uri), ("blob_store", blob if Path(doc.content_key).name == doc.content_key else None),
                  ("local_path", Path(doc.local_path) if doc.local_path else None)]
    for source, path in candidates:
        if path is not None and path.is_file():
            return source, _file_sha(path)
    return None, None


def _file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _zip(package: dict) -> bytes:
    shown = shown_json(package)
    # the texts of a call stay as they were sent and received: their hashes are in the package
    texts = [{k: c[k] for k in ("system", "prompt", "answer")} for c in package["model_calls"]]
    package = {**shown, "model_calls": [{**c, **t} for c, t in zip(shown["model_calls"], texts, strict=True)]}
    package_json = json.dumps(package, indent=2, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    index_html = render_html(package).encode("utf-8")
    sums = f"{_sha(package_json)}  package.json\n{_sha(index_html)}  index.html\n".encode()
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("package.json", package_json), ("index.html", index_html), ("SHA256SUMS", sums)):
            z.writestr(name, data)
    return buf.getvalue()
