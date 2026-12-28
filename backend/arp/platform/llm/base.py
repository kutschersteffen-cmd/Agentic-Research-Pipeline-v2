from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T", bound=BaseModel)


class ModelTimeout(TimeoutError):
    """The model service did not answer within its timeout, after the client's own retries. A `TimeoutError` still, so
    existing handlers keep working; the API answers 502 for this class only, never for a plain `TimeoutError`."""


class LLMUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False
    partly_cached: bool = False  # a sum over several calls, some of them answered from the disk cache: its cost is too low
    batch: bool = False  # served via the Message Batches API: billed at half price
    provider: str = ""
    fallback_from: str = ""  # the Claude model this call would have used, set when Gemini served it instead
    attempts: int = 1
    dropped_items: int = 0  # list elements removed to make the accepted answer validate (a bad citation, a bad item)
    model: str = Field(default="", description="Model id that produced this call, for cost accounting and provenance.")
    prompt_version: str = Field(
        default="",
        description="Short hash of the system prompt used, so a later prompt edit is detectable against "
        "previously persisted output instead of silently blending old and new prompt versions.",
    )
    # Breakdown of input_tokens (which already includes both of these in its
    # total -- see LangChainAnthropicClient's usage accounting) for
    # accurate cost estimation: Anthropic prices a cache read far below and
    # a cache write somewhat above the normal input rate. Always 0 for a
    # provider/call that doesn't use prompt caching.
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    call_ids: list[int] = Field(default_factory=list, description="The stored model calls (`model_calls.call_id`) behind this usage.")


def joined_call_ids(*usages: LLMUsage | None) -> list[int]:
    """The stored calls of all these usages, ascending, each once."""
    return sorted({i for u in usages if u for i in u.call_ids})


class LLMClient(Protocol):
    """The one method every agent calls (LangChainAnthropicClient implements it; test fakes too).

    Every agent in this codebase talks to models exclusively through
    `complete_structured`, never free text, so that outputs are always
    schema-validated before anything downstream trusts them.
    """

    async def complete_structured(
        self,
        *,
        system: str,
        prompt: str,
        output_model: type[T],
        max_validation_retries: int = 2,
        temperature: float = 0.0,
        max_tokens: int = 8192,
        images: list[bytes] | None = None,
    ) -> tuple[T, LLMUsage]:
        """Call the model and return a validated instance of `output_model`.

        Implementations must retry (re-prompting with the validation error)
        up to `max_validation_retries` times if the model's output fails
        Pydantic validation, and must separately retry on transient
        network/rate-limit errors. `images` (PNG bytes) are shown to the
        model before the prompt text.
        """
        ...


class BatchRequestFailed(Exception):
    """A batch entry came back errored, expired or canceled (or not at all)."""

    def __init__(self, result_type: str, error: str = "") -> None:
        super().__init__(f"batch request {result_type}" + (f": {error}" if error else ""))
        self.result_type = result_type
        self.error = error
