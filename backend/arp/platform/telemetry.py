"""OpenTelemetry span helper for the agentic stack (`docs/AGENTIC_ARCHITECTURE.md` §2a, §8).

`opentelemetry` is an optional extra: when it is absent (or no SDK exporter is configured), `span()` is a zero-cost
context manager that still notifies any registered in-process listener (used by tests and local trace hooks).
Platform layer: imports only the Python standard library.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from typing import Any

SpanListener = Callable[[str, dict[str, Any], BaseException | None], None]

_TRACER_NAME = "arp.agentic"
_listeners: list[SpanListener] = []


def _scalar_attrs(attrs: dict[str, Any]) -> dict[str, str | int | float | bool]:
    out: dict[str, str | int | float | bool] = {}
    for key, value in attrs.items():
        if isinstance(value, bool | int | float | str):
            out[key] = value
        elif value is not None:
            out[key] = str(value)
    return out


def _otel_trace():
    try:
        from opentelemetry import trace  # type: ignore[import-not-found]
    except ImportError:
        return None
    return trace


def add_listener(listener: SpanListener) -> None:
    """Register an in-process span observer `(name, attrs, exc_or_none)`."""
    if listener not in _listeners:
        _listeners.append(listener)


def remove_listener(listener: SpanListener) -> None:
    if listener in _listeners:
        _listeners.remove(listener)


@contextmanager
def span(name: str, **attrs: Any) -> Iterator[Any]:
    """Run a block inside an OpenTelemetry span when installed, notifying any registered listeners."""
    clean = _scalar_attrs(attrs)
    trace = _otel_trace()
    err: BaseException | None = None
    if trace is None:
        try:
            yield None
        except BaseException as exc:
            err = exc
            raise
        finally:
            for listener in list(_listeners):
                listener(name, clean, err)
        return
    tracer = trace.get_tracer(_TRACER_NAME)
    with tracer.start_as_current_span(name, attributes=clean) as otel_span:
        try:
            yield otel_span
        except BaseException as exc:
            err = exc
            otel_span.record_exception(exc)
            with suppress(Exception):
                otel_span.set_status(trace.Status(trace.StatusCode.ERROR, str(exc)))
            raise
        finally:
            for listener in list(_listeners):
                listener(name, clean, err)


def configure_otlp(endpoint: str | None = None, *, service_name: str = "arp-backend") -> bool:
    """Configure an OpenTelemetry OTLP exporter when the optional SDK is installed and an endpoint is given."""
    if not endpoint:
        return False
    try:
        from opentelemetry import trace  # type: ignore[import-not-found]
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter  # type: ignore[import-not-found]
        from opentelemetry.sdk.resources import Resource  # type: ignore[import-not-found]
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore[import-not-found]
        from opentelemetry.sdk.trace.export import BatchSpanProcessor  # type: ignore[import-not-found]
    except ImportError:
        return False
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    return True
