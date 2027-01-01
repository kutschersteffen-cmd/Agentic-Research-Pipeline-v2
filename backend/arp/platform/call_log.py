"""The log of model calls (spec model-call-log): `logged` makes a client store each of its calls, with the person and the job
it was made for. A call the Argus run trace stores itself (`arp.job_runtime.run_trace.RecordingClient`) is left to it."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from pydantic import BaseModel

from arp.core.errors import NotConfigured
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage, T
from arp.platform.trace import CallRecord, get_trace_recorder

logger = logging.getLogger(__name__)
MAX_ERROR_CHARS = 500
MAX_STORE_SECONDS = 2.0  # about 2 ms is normal; a database that hangs must not hold up each answer

_asked_by: ContextVar[str | None] = ContextVar("call_log_asked_by", default=None)
_job_id: ContextVar[int | None] = ContextVar("call_log_job_id", default=None)
_in_run_trace: ContextVar[bool] = ContextVar("call_log_in_run_trace", default=False)


def note_person(user_id: str) -> None:
    """The signed-in person of this request."""
    _asked_by.set(user_id)


def note_job(job_id: int, asked_by: str | None) -> None:
    """The job this task runs and the person who queued it; None for a clock's job, also when a person's context started the task."""
    _job_id.set(job_id)
    _asked_by.set(asked_by)


def asked_by() -> str | None:
    return _asked_by.get()


@contextmanager
def stored_by_run_trace() -> Iterator[None]:
    """The run trace stores the call made inside, so the client below it does not."""
    token = _in_run_trace.set(True)
    try:
        yield
    finally:
        _in_run_trace.reset(token)


def origin(output_model: type[BaseModel]) -> dict[str, Any]:
    """Which kind of question a call is, and for which job and person it is made."""
    step = f"{output_model.__module__}.{output_model.__name__}".removeprefix("arp.")
    return {"step": step, "job_id": _job_id.get(), "asked_by": _asked_by.get()}


def answered(answer: BaseModel, usage: LLMUsage, seconds: float, configured_model: str | None) -> dict[str, Any]:
    """The `CallRecord` fields of a call that returned."""
    model = usage.model or configured_model or ""
    return {
        "answer": answer.model_dump(mode="json"), "seconds": seconds, "model": model, "configured_model": configured_model,
        "provider": usage.provider, "prompt_version": usage.prompt_version, "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens, "cache_read_tokens": usage.cache_read_tokens,
        "cache_creation_tokens": usage.cache_creation_tokens, "cost_usd": estimate_cost_usd(model, usage),
        "fallback_from": usage.fallback_from or None, "retry_no": max(usage.attempts - 1, 0)}


def failed(exc: Exception, seconds: float, configured_model: str | None) -> dict[str, Any]:
    """The `CallRecord` fields of a call that raised."""
    return {"answer": None, "seconds": seconds, "model": configured_model or "", "configured_model": configured_model,
            "error": str(exc)[:MAX_ERROR_CHARS]}


def logged(client: LLMClient, configured_model: str) -> LLMClient:
    """`client` itself, which from now on stores each `complete_structured` call. It keeps its class: callers ask for it."""

    async def complete_structured(*, system: str, prompt: str, output_model: type[T], **options: Any) -> tuple[T, LLMUsage]:
        async def ask() -> tuple[T, LLMUsage]:
            return await type(client).complete_structured(client, system=system, prompt=prompt, output_model=output_model, **options)

        async def store(outcome: dict[str, Any]) -> None:
            await _store(CallRecord(run_id=None, attempt_no=None, company_key=None, role=None, field_id=None, field_ids=[],
                                    system=system, prompt=prompt, **origin(output_model), **outcome))

        if _in_run_trace.get():
            return await ask()
        started = time.perf_counter()
        try:
            answer, usage = await ask()
        except Exception as exc:
            await store(failed(exc, time.perf_counter() - started, configured_model))
            raise
        await store(answered(answer, usage, time.perf_counter() - started, configured_model))
        return answer, usage

    client.complete_structured = complete_structured  # type: ignore[method-assign]
    return client


async def _store(call: CallRecord) -> None:
    """Writes off the event loop. A failed or slow write never reaches the caller, and its message stays out of the log: a
    database error can carry the whole prompt."""
    try:
        await asyncio.wait_for(asyncio.to_thread(get_trace_recorder().record_call, call), MAX_STORE_SECONDS)
    except NotConfigured:
        pass  # no database: nothing to record in
    except Exception as exc:  # noqa: BLE001 - see the docstring
        logger.warning("could not store a model call of step %s: %s", call.step, type(exc).__name__)
