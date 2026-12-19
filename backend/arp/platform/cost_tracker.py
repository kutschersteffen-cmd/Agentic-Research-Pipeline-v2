from __future__ import annotations

from arp.platform.llm.base import LLMUsage

# List prices (USD per 1M tokens). Update as pricing changes; this only
# drives the informational cost estimate shown in run manifests, never
# billing. Corrected against Anthropic's current published rates -- several
# entries here had drifted (e.g. claude-sonnet-5 was listed at $3/$15,
# actually $2/$10).
_PRICE_PER_MILLION_TOKENS: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5-20251001": (1.0, 5.0),
    # Gemini models (ai.google.dev pricing; -eu gateway suffixes normalize to the base model)
    "gemini-4-neon": (2.5, 12.5),
    "gemini-4-argon": (2.0, 10.0),
    "gemini-4-hydrogen": (0.15, 0.75),
    "gemini-3.8-pro": (1.5, 7.5),
    "gemini-3.8-flash": (0.75, 3.75),
}
_DEFAULT_PRICE = (3.0, 15.0)

# Prompt-cache multipliers. Gemini implicit cache reads: 0.05x on flagship Gemini 4 (Argon/Neon),
# 0.1x on Flash/Hydrogen (default); no write premium.
_CACHE_READ_MULTIPLIER: dict[str, float] = {
    "claude-opus-5-5": 0.05,
    "claude-sonnet-5-5": 0.05,
    "gemini-4-argon": 0.05,
    "gemini-4-neon": 0.05,
}
_DEFAULT_CACHE_READ_MULTIPLIER = 0.1
_CACHE_WRITE_MULTIPLIER = 1.25


def estimate_cost_usd(model: str, usage: LLMUsage) -> float:
    if usage.cached:
        return 0.0
    base_model = model[:-3] if model.endswith("-eu") else model
    input_price, output_price = _PRICE_PER_MILLION_TOKENS.get(base_model, _DEFAULT_PRICE)
    # input_tokens is already the grand total (base + cache_read + cache_creation),
    # so the base/regular share is the remainder.
    base_input_tokens = usage.input_tokens - usage.cache_read_tokens - usage.cache_creation_tokens
    cost = (
        (base_input_tokens / 1_000_000) * input_price
        + (usage.cache_read_tokens / 1_000_000) * input_price * _CACHE_READ_MULTIPLIER.get(base_model, _DEFAULT_CACHE_READ_MULTIPLIER)
        + (usage.cache_creation_tokens / 1_000_000) * input_price * _CACHE_WRITE_MULTIPLIER
        + (usage.output_tokens / 1_000_000) * output_price
    )
    return cost * 0.5 if usage.batch else cost  # batch discount stacks with the cache multipliers


def combine_usage(*usages: LLMUsage) -> LLMUsage:
    """Summed tokens of the calls that hit the API; a disk-cache hit spent nothing."""
    live = [u for u in usages if not u.cached]
    return LLMUsage(
        input_tokens=sum(u.input_tokens for u in live),
        output_tokens=sum(u.output_tokens for u in live),
        cache_read_tokens=sum(u.cache_read_tokens for u in live),
        cache_creation_tokens=sum(u.cache_creation_tokens for u in live),
        cached=all(u.cached for u in usages) if usages else False,
        batch=any(u.batch for u in live),
    )
