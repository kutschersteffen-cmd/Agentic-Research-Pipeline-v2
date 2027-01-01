import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { GAP } from "../lib/gap";

/** One stored model call: full run_trace telemetry, prompt/answer view, and retrieval chunks (sent vs dropped). The Step tab
 * of an Argus run, and an opened model step in a value's trail. */
export function StepDetail({ callId }: { callId: number }) {
  const [view, setView] = useState<"full" | "chunks">("full");
  const detail = useQuery({ queryKey: ["model-call", callId], queryFn: () => api.getModelCall(callId), staleTime: Infinity });
  if (detail.isError) return <p className="error-text ctx-empty" role="alert">Could not load this call.</p>;
  const d = detail.data;
  if (!d) return <p className="muted ctx-empty loading" role="status">Loading…</p>;
  if (d.redacted) return <p className="muted ctx-empty">Hidden for your role</p>;

  const chunks = d.chunks ?? [];
  const sent = chunks.filter((c) => c.sent);
  const dropped = chunks.filter((c) => !c.sent);
  const meta = [
    d.model,
    d.seconds != null && `${d.seconds.toFixed(1)} s`,
    d.input_tokens != null && `${d.input_tokens} in`,
    d.output_tokens != null && `${d.output_tokens} out`,
    (d.cache_read_tokens ?? 0) > 0 && `${d.cache_read_tokens} cache`,
    d.cost_usd != null && `$${d.cost_usd.toFixed(4)}`,
    (d.retry_no ?? 0) > 0 && `retry #${d.retry_no}`,
    d.fallback_from && `fallback from ${d.fallback_from}`,
  ].filter(Boolean).join(GAP);

  return (
    <div className="step-detail">
      {meta && <p className="mono">{meta}</p>}
      {chunks.length > 0 && (
        <div className="seg" role="group" aria-label="Call detail view">
          <button type="button" aria-pressed={view === "full"} onClick={() => setView("full")}>Prompt & Answer</button>
          <button type="button" aria-pressed={view === "chunks"} onClick={() => setView("chunks")}>Chunks ({sent.length}/{chunks.length})</button>
        </div>
      )}
      {d.error && <p className="error-text" role="alert">{d.error}</p>}
      {view === "chunks" ? (
        <>
          <p className="mono muted">{sent.length} sent{GAP}{dropped.length} dropped by retrieval gate</p>
          <ul className="wb-lines mono">
            {chunks.map((c) => (
              <li key={`${c.rank}-${c.chunk_id}`}>
                <span>#{c.rank}</span>
                <span>{c.chunk_id}</span>
                <span className={c.sent ? "gb-st-done" : "muted"}>{c.sent ? "Sent" : "Dropped"}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          {d.system && <><h3>System</h3><pre>{d.system}</pre></>}
          <h3>Prompt</h3>
          <pre>{d.prompt}</pre>
          <h3>Answer</h3>
          <pre>{typeof d.answer === "string" ? d.answer : JSON.stringify(d.answer, null, 2)}</pre>
        </>
      )}
    </div>
  );
}
