"""Local cross-encoder reranking of retrieved chunks. First use downloads ~0.57 GB, and on a
4-core CPU scoring 40 chunks took ~47 s per field, so it is off by default until measured on
target hardware (Settings.rerank_enabled)."""

from __future__ import annotations

import logging

import arp.compute_client as compute_client
from arp import models
from arp.core.model_registry import entry, model_header
from arp.models import local
from arp.schemas.common import DocumentChunk

logger = logging.getLogger(__name__)

# Multilingual (EN/DE) cross-encoder, the smallest multilingual one fastembed
# lists (~0.57GB INT8 ONNX); the smaller ms-marco/jina-tiny models are English-only.
RERANK_MODEL_NAME = "BAAI/bge-reranker-v2-m3-int8"
MINILM_EN_RERANK_MODEL_NAME = "Xenova/ms-marco-MiniLM-L-6-v2"

# Settings.rerank_model -> registry key
RERANK_KEYS = {
    "cross-encoder": "rerank",
    "minilm-en": "rerank_minilm_en",
    "colbert": "rerank_colbert",
}

_unavailable = False  # the multilingual cross-encoder failed to load or score
_minilm_unavailable = False  # the English MiniLM failed; it must not switch the other reranker off


def resolve_rerank_model(model: str, language: str | None = None) -> str:
    """Resolve `Settings.rerank_model` into a concrete reranker name.

    Returns `"minilm-en"` when `model == "minilm-en"` or (`model == "auto"` and
    `not compute_client.models_configured()` and `language == "en"`), else
    `"colbert"` or `"learned"` when `model` is that, else `"cross-encoder"`.
    """
    if model == "minilm-en":
        return "minilm-en"
    if model == "auto":
        if not compute_client.models_configured() and (language or "").lower() == "en":
            return "minilm-en"
        return "cross-encoder"
    if model in ("colbert", "learned"):  # learned has no model here: see learned_ranking.py
        return model
    return "cross-encoder"


def _get_model(model_name: str = RERANK_MODEL_NAME):
    return local.cross_encoder(model_name)


def _score(query: str, texts: list[str]) -> list[float]:
    return [float(s) for s in _get_model().rerank(query, texts)]


def _score_minilm_en(query: str, texts: list[str]) -> list[float]:
    return [float(s) for s in _get_model(MINILM_EN_RERANK_MODEL_NAME).rerank(query, texts)]


def _cloud_scores(query: str, texts: list[str], key: str) -> list[float] | None:
    """`key`'s scores from arp-models, or None when it is not configured, fails or answers a wrong count.
    No local model is ever loaded for it."""
    if not compute_client.models_configured():
        return None
    try:
        scores = compute_client.rerank_scores(query, texts, model_header(entry(key)))
    except Exception as exc:  # noqa: BLE001 - a reranker outage keeps the retrieval order, never stops a run
        logger.warning("Reranker %s unavailable (%s: %s); keeping retrieval order.", key, type(exc).__name__, exc)
        return None
    return scores if scores is not None and len(scores) == len(texts) else None


def _local_scores(resolved: str, query: str, texts: list[str]) -> list[float] | None:
    global _unavailable, _minilm_unavailable
    minilm = resolved == "minilm-en"
    if _minilm_unavailable if minilm else _unavailable:
        return None
    scorer = _score_minilm_en if minilm else _score
    try:
        scores, _ = models.rerank(query, texts, score=lambda q, ts: scorer(q, ts))
        return scores
    except Exception as exc:  # noqa: BLE001
        if minilm:
            _minilm_unavailable = True
        else:
            _unavailable = True
        logger.warning("Reranker %s unavailable (%s: %s); keeping retrieval order.", resolved, type(exc).__name__, exc)
        return None


def rerank(
    query: str,
    chunks: list[DocumentChunk],
    top_n: int,
    scores_out: dict[str, float] | None = None,
    model: str = "cross-encoder",
    texts: list[str] | None = None,
    language: str | None = None,
    meta_out: dict | None = None,
) -> list[DocumentChunk]:
    """At most `top_n` of `chunks`, best score of `model` (a Settings.rerank_model) first. If the
    cross-encoder can't load or score locally, returns `chunks[:top_n]` unchanged, warns once
    and skips every later call in this process (no per-field reload retries)."""
    resolved = resolve_rerank_model(model, language=language)
    if meta_out is not None:
        meta_out["model"] = resolved
    if not chunks:
        return []
    texts = texts if texts is not None else [c.text for c in chunks]
    if resolved == "colbert":
        scores = _cloud_scores(query, texts, RERANK_KEYS[resolved])
    elif compute_client.models_configured():
        scores, _ = models.rerank(query, texts)
    else:
        scores = _local_scores(resolved, query, texts)
    if scores is None:
        return chunks[:top_n]
    if scores_out is not None:
        scores_out.update({c.chunk_id: float(scores[i]) for i, c in enumerate(chunks)})
    order = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)  # stable on ties
    return [chunks[i] for i in order[:top_n]]
