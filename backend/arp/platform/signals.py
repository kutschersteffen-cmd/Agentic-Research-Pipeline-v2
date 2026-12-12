"""Structured pipeline telemetry signals and deterministic failure-cluster diagnostics.

Defines the platform-layer write protocol (`SignalSink`) and pure diagnostic clustering
(`diagnose_signals`) for ARP v2's Self-Improvement Cycle (Phase 1). The Postgres
implementation (`arp.db.signal_store.PostgresSignalStore`) is registered by
`arp.runtime.container.wire()`; without one every `emit_signal()` call is a zero-overhead
no-op unless wrapped in `capture_signals()`.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

SignalStage = Literal["ingestion", "retrieval", "check", "domain", "review"]
SignalSeverity = Literal["info", "warn", "error"]
FixLayer = Literal["parser", "retrieval", "check", "domain_pack", "prompt"]

_FIX_LAYER_BY_STAGE: dict[SignalStage, FixLayer] = {
    "ingestion": "parser",
    "retrieval": "retrieval",
    "check": "check",
    "domain": "domain_pack",
    "review": "prompt",
}

_SEVERITY_RANK: dict[SignalSeverity, int] = {"error": 3, "warn": 2, "info": 1}


class PipelineSignal(BaseModel):
    """One compact, non-PII diagnostic event emitted by a pipeline boundary."""

    model_config = ConfigDict(frozen=True)

    stage: SignalStage
    signal_type: str
    severity: SignalSeverity = "warn"
    run_id: str = ""
    company_id: str = ""
    document_id: str = ""
    field_key: str = ""
    rule_id: str = ""
    page: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class SignalSink(Protocol):
    def record(self, signal: PipelineSignal) -> None:
        """Persist one signal event. Implementations should be safe and non-blocking."""
        ...


class _NoSignalSink:
    def record(self, signal: PipelineSignal) -> None:
        return None


_sink: SignalSink = _NoSignalSink()
_capture_var: ContextVar[list[PipelineSignal] | None] = ContextVar("arp_signal_capture", default=None)
_context_var: ContextVar[dict[str, str] | None] = ContextVar("arp_signal_context", default=None)


def register_signal_sink(sink: SignalSink) -> None:
    """Register the process-wide signal sink (called by `arp.runtime.container.wire()`)."""
    global _sink
    _sink = sink


def get_signal_sink() -> SignalSink:
    return _sink


@contextmanager
def capture_signals() -> Iterator[list[PipelineSignal]]:
    """Capture emitted signals in-memory within the current execution context (for tests/batches)."""
    bucket: list[PipelineSignal] = []
    token = _capture_var.set(bucket)
    try:
        yield bucket
    finally:
        _capture_var.reset(token)


@contextmanager
def signal_context(
    *,
    run_id: str | None = None,
    company_id: str | None = None,
    document_id: str | None = None,
) -> Iterator[None]:
    """Bind run/company/document metadata so nested pipeline calls inherit it automatically."""
    current = dict(_context_var.get() or {})
    if run_id is not None:
        current["run_id"] = run_id
    if company_id is not None:
        current["company_id"] = company_id
    if document_id is not None:
        current["document_id"] = document_id
    token = _context_var.set(current)
    try:
        yield
    finally:
        _context_var.reset(token)


def emit_signal(
    *,
    stage: SignalStage,
    signal_type: str,
    severity: SignalSeverity = "warn",
    run_id: str = "",
    company_id: str = "",
    document_id: str = "",
    field_key: str = "",
    rule_id: str = "",
    page: int | None = None,
    payload: dict[str, Any] | None = None,
) -> PipelineSignal:
    """Emit a structured pipeline signal. Never raises on sink errors."""
    ctx = _context_var.get() or {}
    sig = PipelineSignal(
        stage=stage,
        signal_type=signal_type,
        severity=severity,
        run_id=run_id or ctx.get("run_id", ""),
        company_id=company_id or ctx.get("company_id", ""),
        document_id=document_id or ctx.get("document_id", ""),
        field_key=field_key,
        rule_id=rule_id,
        page=page,
        payload=dict(payload or {}),
    )
    captured = _capture_var.get()
    if captured is not None:
        captured.append(sig)
    try:
        _sink.record(sig)
    except Exception:  # noqa: BLE001
        logger.debug("Pipeline signal sink failed for %s/%s", stage, signal_type, exc_info=True)
    return sig


class SignalTrace(BaseModel):
    run_id: str = ""
    company_id: str = ""
    document_id: str = ""
    page: int | None = None
    rule_id: str = ""


class FailureCluster(BaseModel):
    cluster_id: str
    stage: SignalStage
    signal_type: str
    target_key: str
    severity: SignalSeverity
    occurrences: int
    unique_companies: int
    unique_runs: int
    override_rate: float | None = None
    systemic: bool
    recommended_fix_layer: FixLayer
    sample_traces: list[SignalTrace] = Field(default_factory=list)


class DiagnosticReport(BaseModel):
    generated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    total_signals: int
    actionable_signals: int
    unique_runs: int
    unique_companies: int
    min_companies: int
    min_occurrences: int
    min_override_rate: float
    clusters: list[FailureCluster] = Field(default_factory=list)


def _fix_layer_for_cluster(stage: SignalStage, signal_type: str, items: list[PipelineSignal]) -> FixLayer:
    if stage == "review" and signal_type == "hitl_override":
        reasons = {str(s.payload.get("reason_code", "")).lower() for s in items}
        if any("modality" in r or "grounding" in r or "scale" in r for r in reasons):
            return "check"
        return "prompt"
    return _FIX_LAYER_BY_STAGE[stage]


def _max_severity(items: list[PipelineSignal]) -> SignalSeverity:
    best: SignalSeverity = "info"
    for item in items:
        if _SEVERITY_RANK[item.severity] > _SEVERITY_RANK[best]:
            best = item.severity
    return best


def _sample_traces(items: list[PipelineSignal], limit: int = 5) -> list[SignalTrace]:
    seen: set[tuple[str, str, str, int | None, str]] = set()
    traces: list[SignalTrace] = []
    for sig in items:
        key = (sig.run_id, sig.company_id, sig.document_id, sig.page, sig.rule_id)
        if key in seen:
            continue
        seen.add(key)
        traces.append(
            SignalTrace(
                run_id=sig.run_id,
                company_id=sig.company_id,
                document_id=sig.document_id,
                page=sig.page,
                rule_id=sig.rule_id,
            )
        )
        if len(traces) >= limit:
            break
    return traces


def diagnose_signals(
    signals: Sequence[PipelineSignal],
    *,
    min_companies: int = 3,
    min_occurrences: int = 3,
    min_override_rate: float = 0.15,
    include_info: bool = False,
) -> DiagnosticReport:
    """Deterministically group signals into ranked, evidence-backed failure clusters."""
    all_runs = {s.run_id for s in signals if s.run_id}
    all_companies = {s.company_id for s in signals if s.company_id}
    actionable = [s for s in signals if include_info or s.severity != "info"]

    field_totals: dict[str, int] = {}
    for sig in signals:
        if sig.field_key:
            field_totals[sig.field_key] = field_totals.get(sig.field_key, 0) + 1

    grouped: dict[tuple[SignalStage, str, str], list[PipelineSignal]] = {}
    for sig in actionable:
        target = sig.field_key or sig.rule_id or "*"
        grouped.setdefault((sig.stage, sig.signal_type, target), []).append(sig)

    clusters: list[FailureCluster] = []
    for (stage, sig_type, target), items in grouped.items():
        companies = {s.company_id for s in items if s.company_id}
        runs = {s.run_id for s in items if s.run_id}
        override_rate: float | None = None
        if sig_type == "hitl_override":
            denom = max(len(all_companies), field_totals.get(target, 0), len(items))
            override_rate = round(len(items) / denom, 4) if denom > 0 else 1.0

        systemic = (
            len(companies) >= min_companies
            or len(items) >= min_occurrences
            or (override_rate is not None and override_rate >= min_override_rate)
        )
        clusters.append(
            FailureCluster(
                cluster_id=f"{stage}:{sig_type}:{target}",
                stage=stage,
                signal_type=sig_type,
                target_key=target,
                severity=_max_severity(items),
                occurrences=len(items),
                unique_companies=len(companies),
                unique_runs=len(runs),
                override_rate=override_rate,
                systemic=systemic,
                recommended_fix_layer=_fix_layer_for_cluster(stage, sig_type, items),
                sample_traces=_sample_traces(items),
            )
        )

    clusters.sort(
        key=lambda c: (
            not c.systemic,
            -_SEVERITY_RANK[c.severity],
            -c.unique_companies,
            -c.occurrences,
            c.cluster_id,
        )
    )

    return DiagnosticReport(
        total_signals=len(signals),
        actionable_signals=len(actionable),
        unique_runs=len(all_runs),
        unique_companies=len(all_companies),
        min_companies=min_companies,
        min_occurrences=min_occurrences,
        min_override_rate=min_override_rate,
        clusters=clusters,
    )


def format_diagnostic_markdown(report: DiagnosticReport) -> str:
    """Render a DiagnosticReport into a crisp Markdown engineering triage summary."""
    lines = [
        "# Pipeline Diagnostic Triage Report",
        "",
        f"- **Generated:** {report.generated_at}",
        f"- **Signals scanned:** {report.total_signals} ({report.actionable_signals} actionable) "
        f"across {report.unique_runs} run(s) and {report.unique_companies} company/companies",
        f"- **Systemic thresholds:** `min_companies={report.min_companies}`, "
        f"`min_occurrences={report.min_occurrences}`, `min_override_rate={report.min_override_rate:.0%}`",
        "",
    ]
    if not report.clusters:
        lines.append("_No actionable failure clusters detected._")
        return "\n".join(lines) + "\n"

    lines.extend([
        "| Systemic | Severity | Fix Layer | Signal | Target | Hits | Companies | Override Rate | Sample Trace |",
        "|---|---|---|---|---|---:|---:|---:|---|",
    ])
    for c in report.clusters:
        sys_badge = "YES" if c.systemic else "no"
        rate_str = f"{c.override_rate:.1%}" if c.override_rate is not None else "—"
        sample = ""
        if c.sample_traces:
            t = c.sample_traces[0]
            parts = [p for p in (t.run_id, t.company_id, f"p.{t.page}" if t.page is not None else "") if p]
            sample = " / ".join(parts)
        lines.append(
            f"| {sys_badge} | `{c.severity}` | `{c.recommended_fix_layer}` | `{c.signal_type}` "
            f"| `{c.target_key}` | {c.occurrences} | {c.unique_companies} | {rate_str} | {sample} |"
        )
    return "\n".join(lines) + "\n"
