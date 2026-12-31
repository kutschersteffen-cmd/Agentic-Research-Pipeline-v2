"""Theme funnel: embeddings -> cross-encoder -> NLI over one company x activity pair, so the LLM debate
only runs for pairs whose documents actually state the activity (spec 2026-11-01-theme-funnel-design)."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np

from arp import models
from arp.config import Settings
from arp.db.schema_choice import SchemaChoice
from arp.retrieval.embeddings import EMBED_MODEL_NAME
from arp.retrieval.sections import CHUNKER_VERSION, Chunk, chunks_of, sections_of
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.thematic import ActivityDefinition, FunnelRecord, ThemeDefinition

# Stage words (spec amendment B): early-stage evidence must reach the funnel, not only revenue language.
STAGE_WORDS = [
    "research programme", "prototype", "lab-scale", "proof of concept",
    "pilot plant", "demonstrator", "first commercial", "pre-series", "order", "FID",
    "segment revenue", "capacity", "backlog", "market share",
]
POSITIVE_PREFIX = "The company researches, develops, pilots, manufactures or sells"


@dataclass(frozen=True)
class FunnelQuery:
    """What the funnel searches for, built from the whole taxonomy version and its generated schema fields."""

    keywords: list[str]
    query: str
    rerank_query: str
    positives: list[str]
    search_queries: tuple[str, ...] = ()
    extra_keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class RoleProbeResult:
    """Role-specific NLI verdict separating active producers from customers/users and planned future JVs (AC-32)."""

    role: str
    active_producer: bool
    sentence: str
    scores: dict[str, float]
    claims: dict[str, str]


def _schema_search_additions(
    schema: DataPointSchema | None, activity: ActivityDefinition, fields: list, choice: SchemaChoice | None = None,
) -> tuple[list, tuple[str, ...], tuple[str, ...]]:
    """Extract analyst-added keywords and declarative search queries from active, non-retired schema fields. With a stored choice
    the fields that were switched off count too (they are `parked`), so a value that is off never changes what a search finds."""
    if schema is None:
        return fields, (), ()
    from arp.research.taxonomy_schema import _taxonomy_id, activity_field_set, all_fields_of

    tid = _taxonomy_id(schema)
    defaults = {f.field_id: f for f in (all_fields_of(activity, tid, 1) if choice else activity_field_set(activity, tid, 1))}
    active_fields = [f for f in fields if f.status != "retired"]
    questions: dict[str, str] = {}
    extras: dict[str, str] = {}
    parked = [FieldDefinition.model_validate(v) for v in choice.parked.values()] if choice else []
    for field in [*schema.fields, *parked]:
        base = defaults.get(field.field_id)
        if base is None or field.status == "retired":
            continue
        original = {k.casefold() for k in base.seed_keywords}
        for term in field.seed_keywords:
            cleaned = term.strip()
            if cleaned and cleaned.casefold() not in original:
                extras.setdefault(cleaned.casefold(), cleaned)
        for question in field.search_queries:
            cleaned = question.strip()
            if cleaned:
                questions.setdefault(cleaned.casefold(), cleaned)
    return active_fields, tuple(questions.values()), tuple(extras.values())


def funnel_query(
    theme: ThemeDefinition | None, activity: ActivityDefinition, schema: DataPointSchema | None = None, choice: SchemaChoice | None = None,
) -> FunnelQuery:
    """`choice`: what the schema's theme chose to ask (spec theme-lab-draft-schema). The names and words of the four percentage
    fields then come from the activity, not from the schema, so switching a value off never changes which companies are found."""
    # deferred: taxonomy_schema imports the storage layer
    from arp.research.taxonomy_schema import ONLY_FOR_READING, activity_fields, schema_fields_for_activity

    raw_fields = (schema_fields_for_activity(schema, activity.activity_id) if schema is not None and choice is None
                  else activity_fields(activity, theme.theme_id if theme else "", 0))
    fields, search_queries, extra_keywords = _schema_search_additions(schema, activity, raw_fields, choice)
    keywords: list[str] = []
    for kw in [*activity.seed_keywords, *(k for f in fields for k in f.seed_keywords if k not in ONLY_FOR_READING), *extra_keywords, *STAGE_WORDS]:
        if kw.lower() not in {k.lower() for k in keywords}:
            keywords.append(kw)
    technologies = theme.technologies if theme else []
    definitions = theme.definitions if theme else []
    lines = [
        f"{activity.name}: {activity.in_scope_description}",
        theme.description if theme else "",
        f"Technologies: {', '.join(t.name for t in technologies)}" if technologies else "",
        f"Definitions: {'; '.join(f'{d.term}: {d.text}' for d in definitions)}" if definitions else "",
    ]
    query = "\n".join(line for line in lines if line)
    return FunnelQuery(
        keywords=keywords,
        search_queries=search_queries,
        extra_keywords=extra_keywords,
        query=query,
        rerank_query=f"{query}\nEvidence: {'; '.join(f.name for f in fields)}",
        positives=[f"{POSITIVE_PREFIX} {activity.name}.",
                   f"{POSITIVE_PREFIX} the following: {activity.in_scope_description}"],
    )


def role_claims(activity: ActivityDefinition) -> dict[str, str]:
    """Explicit NLI role hypotheses separating active producers/vendors from customers/users and planned future JVs."""
    target = activity.name
    return {
        "active_producer": f"The company currently manufactures, supplies, or generates revenue from {target}.",
        "customer_user": f"The company only buys, uses, or deploys {target} internally as a customer.",
        "planned_future": f"The company only announced a planned future joint venture or non-binding intention for {target}.",
    }


def extract_bounded_sentence(text: str, cues: list[str]) -> tuple[int, str] | None:
    """Return (start, sentence) for a complete, table-free interior sentence matching any cue, or None on fragments."""
    boundaries = [m.end() for m in re.finditer(r"[.!?](?=\s+[A-Z])", text)]
    if len(boundaries) < 2:
        return None
    patterns = [re.compile(re.escape(c.strip()), re.I) for c in cues if c.strip()]
    choices: list[tuple[bool, int, int, str]] = []
    for left, right in zip(boundaries, boundaries[1:], strict=False):
        span = text[left:right]
        start = left + len(span) - len(span.lstrip())
        sent = text[start:right]
        if len(sent) < 15 or "|" in sent:
            continue
        if patterns and not any(p.search(sent) for p in patterns):
            continue
        choices.append((not bool(re.search(r"\bwe\b", sent, re.I)), abs((start + right) // 2 - 220), start, sent))
    if not choices:
        return None
    _, _, start, sent = min(choices)
    return start, sent


def probe_passage_role(
    passage: str, activity: ActivityDefinition, *, t_entail: float = 0.8,
) -> RoleProbeResult:
    """Classify a passage's role (active_producer vs. customer_user vs. planned_future) via NLI (AC-32)."""
    cues = [activity.name, *activity.seed_keywords]
    extracted = extract_bounded_sentence(passage, cues)
    target = extracted[1] if extracted else passage
    claims = role_claims(activity)
    with _LOCK:
        entail, _ = models.classify([target], list(claims.values()), hypothesis="{}")
    row = entail[0]
    scores = {role: float(row[claim]) for role, claim in claims.items()}
    top_role = max(scores, key=lambda r: scores[r])
    active_ok = (
        scores["active_producer"] >= t_entail
        and scores["active_producer"] > scores["customer_user"]
        and scores["active_producer"] > scores["planned_future"]
    )
    role = "active_producer" if active_ok else (top_role if scores[top_role] >= t_entail else "uncertain")
    return RoleProbeResult(role=role, active_producer=active_ok, sentence=target, scores=scores, claims=claims)


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_PASSAGE_SENTENCES = 3  # NLI entailment saturates on whole chunks; 3-sentence passages keep statements apart


def _stored_style_chunk(doc: SourceDocument, chunk: Chunk) -> DocumentChunk:
    """A chunk of the document index's chunker, as the funnel's passage type. Its id names the parser and the chunker, so a
    re-parse or a re-cut never reuses the stored vector of the old text (`f` keeps it apart from the index's own ids)."""
    chunk_id = f"chk_{doc.doc_id}_{doc.parser_version or 'none'}_{CHUNKER_VERSION}_f{chunk.char_start}_{chunk.char_end}"
    return DocumentChunk(
        chunk_id=chunk_id, doc_id=doc.doc_id, company_id=doc.company_id,
        doc_type=doc.doc_type, page=chunk.page, text=chunk.text, char_start=chunk.char_start, char_end=chunk.char_end)


def chunks_for(documents: list[SourceDocument]) -> list[DocumentChunk]:
    """The funnel's passages: every chunk of every document (no keyword filter), split into 3-sentence windows."""
    out: list[DocumentChunk] = []
    for chunk in (_stored_style_chunk(doc, c) for doc in documents for c in chunks_of(doc, sections_of(doc))):
        sentences = [x for x in _SENTENCE_END.split(chunk.text) if x.strip()]
        if len(sentences) <= _PASSAGE_SENTENCES:
            out.append(chunk)
            continue
        for n, i in enumerate(range(0, len(sentences), _PASSAGE_SENTENCES)):
            text = " ".join(sentences[i:i + _PASSAGE_SENTENCES])
            out.append(chunk.model_copy(update={"chunk_id": f"{chunk.chunk_id}#s{n}", "text": text}))
    return out


# Without Postgres, vectors are kept in-process so each document embeds once per company, not once per activity.
# shortcut: bounded LRU, lost on restart; run `documents warm --embed` with Postgres for anything larger.
_MEMO: OrderedDict[str, np.ndarray] = OrderedDict()
_MEMO_MAX = 50_000
_LOCK = threading.Lock()  # score_pair runs in worker threads; the local model is not thread-safe


def _memo_key(chunk: DocumentChunk) -> str:
    return f"{chunk.chunk_id}#{hashlib.sha256(chunk.text.encode('utf-8')).hexdigest()[:16]}"


def passage_vectors(chunks: list[DocumentChunk], content_store) -> dict[str, np.ndarray]:
    """One vector per chunk_id, read from the chunk-embeddings store where present (same keys and model as
    select_evidence's hybrid ranking); only missing chunks are embedded, then stored back."""
    with _LOCK:
        if content_store:
            cached = content_store.lookup_embeddings([c.chunk_id for c in chunks], EMBED_MODEL_NAME)
        else:
            cached = {c.chunk_id: _MEMO[_memo_key(c)] for c in chunks if _memo_key(c) in _MEMO}
        missing = [c for c in chunks if c.chunk_id not in cached]
        if missing:
            vectors, _ = models.embed([c.text for c in missing])
            new = {c.chunk_id: vectors[i] for i, c in enumerate(missing)}
            if content_store:
                content_store.store_embeddings(new, EMBED_MODEL_NAME)
            else:
                for c in missing:
                    _MEMO[_memo_key(c)] = new[c.chunk_id]
                while len(_MEMO) > _MEMO_MAX:
                    _MEMO.popitem(last=False)
            cached = {**cached, **new}
        return cached


def standin_record(
    settings: Settings, company_id: str, activity_id: str, passages: list[DocumentChunk], thresholds: dict[str, float],
) -> FunnelRecord | None:
    """With ARP_STANDINS_DIR set and `funnel/<company_id>__<activity_id>.json` there (`rerank_max`, `entail_positive`),
    the pair's record: those two numbers, the first passage as the best one, `passed` from the thresholds; no model
    runs. None when there is no stand-in folder or no file."""
    if settings.standins_dir is None:
        return None
    path = settings.standins_dir / "funnel" / f"{company_id}__{activity_id}.json"
    if not path.exists():
        return None
    numbers = json.loads(path.read_text())
    rerank_max, entail = numbers["rerank_max"], float(numbers["entail_positive"])
    first = passages[0]
    return FunnelRecord(
        passed=rerank_max is None or (rerank_max >= thresholds["t_rerank"] and entail >= thresholds["t_entail"]),
        rerank_max=rerank_max, entail_positive=entail, best_passage=first.text, best_doc_id=first.doc_id,
        passages_scored=len(passages), thresholds=thresholds)


def score_pair(
    documents: list[SourceDocument], activity: ActivityDefinition, thresholds: dict[str, float], content_store=None,
    query: FunnelQuery | None = None, *, role_probe: bool = False,
) -> FunnelRecord:
    """The pair scored over every chunk of its documents (the tuning commands' view of the funnel)."""
    return score_passages(chunks_for(documents), activity, thresholds, content_store, query, role_probe=role_probe)


def score_passages(
    chunks: list[DocumentChunk], activity: ActivityDefinition, thresholds: dict[str, float], content_store=None,
    query: FunnelQuery | None = None, *, role_probe: bool = False,
) -> FunnelRecord:
    """The pair scored over exactly these passages: a theme run passes the evidence the debate will read."""
    q = query or funnel_query(None, activity)
    negatives = [activity.out_of_scope_description, *activity.contrast_statements]
    base = {"thresholds": thresholds, "query": q.query, "rerank_query": q.rerank_query, "positives": q.positives}
    if not chunks:
        return FunnelRecord(passed=False, rerank_max=None, entail_positive=0.0, best_passage="", best_doc_id="",
                            passages_scored=0, positive=q.positives[0], **base)

    vectors = passage_vectors(chunks, content_store)
    with _LOCK:
        qv, embed_prov = models.embed([q.query])
    qn = qv[0] / (np.linalg.norm(qv[0]) or 1.0)
    sims = [float(np.dot(vectors[c.chunk_id], qn) / (np.linalg.norm(vectors[c.chunk_id]) or 1.0)) for c in chunks]
    top = [chunks[i] for i in sorted(range(len(chunks)), key=lambda i: -sims[i])[: int(thresholds["k1"])]]

    with _LOCK:
        scores, rerank_prov = models.rerank(q.rerank_query, [c.text for c in top])
    if scores is None:  # rerank service down: keep embedding order and let the debate decide
        rerank_max = None
        kept = top[: int(thresholds["k2"])]
    else:
        order = sorted(range(len(top)), key=lambda i: -scores[i])[: int(thresholds["k2"])]
        kept = [top[i] for i in order]
        rerank_max = float(max(scores))

    with _LOCK:
        entail, nli_prov = models.classify([c.text for c in kept], [*q.positives, *negatives], hypothesis="{}")
    winner = next(
        ((i, p) for i, s in enumerate(entail) for p in q.positives
         if s[p] >= thresholds["t_entail"] and all(s[p] > s[n] for n in negatives)),
        None,
    )
    best, positive = winner or max(((i, p) for i in range(len(kept)) for p in q.positives),
                                   key=lambda ip: entail[ip[0]][ip[1]])
    passed = rerank_max is None or (rerank_max >= thresholds["t_rerank"] and winner is not None)
    entail_negatives = {n: entail[best][n] for n in negatives}
    model_log: list[dict] = [embed_prov, rerank_prov, nli_prov]
    if role_probe and passed and rerank_max is not None:
        probe = probe_passage_role(kept[best].text, activity, t_entail=thresholds["t_entail"])
        entail_negatives[probe.claims["customer_user"]] = probe.scores["customer_user"]
        entail_negatives[probe.claims["planned_future"]] = probe.scores["planned_future"]
        model_log.append({
            "stage": "role_nli", "role": probe.role, "active_producer": probe.active_producer,
            "scores": probe.scores, "sentence": probe.sentence,
        })
        if not probe.active_producer:
            passed = False
    return FunnelRecord(
        passed=passed,
        rerank_max=rerank_max,
        entail_positive=entail[best][positive],
        entail_negatives=entail_negatives,
        best_passage=kept[best].text,
        best_doc_id=kept[best].doc_id,
        passages_scored=len(kept),
        models=model_log,
        positive=positive,
        **base,
    )


def pair_scores(
    documents: list[SourceDocument], activity: ActivityDefinition, thresholds: dict[str, float], content_store=None,
    query: FunnelQuery | None = None,
) -> tuple[float | None, float | None] | None:
    """`arp golden-set funnel-tune`'s two numbers for one pair, over the passages score_pair keeps (k1, k2): R, the best
    rerank score (None when rerank returned None), and D, the highest positive entailment on a kept passage where that
    positive beats every negative (None when none does). None when the documents have no passage."""
    q = query or funnel_query(None, activity)
    negatives = [activity.out_of_scope_description, *activity.contrast_statements]
    chunks = chunks_for(documents)
    if not chunks:
        return None
    vectors = passage_vectors(chunks, content_store)
    with _LOCK:
        qv, _ = models.embed([q.query])
    qn = qv[0] / (np.linalg.norm(qv[0]) or 1.0)
    sims = [float(np.dot(vectors[c.chunk_id], qn) / (np.linalg.norm(vectors[c.chunk_id]) or 1.0)) for c in chunks]
    top = [chunks[i] for i in sorted(range(len(chunks)), key=lambda i: -sims[i])[: int(thresholds["k1"])]]
    with _LOCK:
        scores, _ = models.rerank(q.rerank_query, [c.text for c in top])
    if scores is None:
        rerank_max, kept = None, top[: int(thresholds["k2"])]
    else:
        kept = [top[i] for i in sorted(range(len(top)), key=lambda i: -scores[i])[: int(thresholds["k2"])]]
        rerank_max = float(max(scores))
    with _LOCK:
        entail, _ = models.classify([c.text for c in kept], [*q.positives, *negatives], hypothesis="{}")
    beating = [s[p] for s in entail for p in q.positives if all(s[p] > s[n] for n in negatives)]
    return rerank_max, max(beating, default=None)
