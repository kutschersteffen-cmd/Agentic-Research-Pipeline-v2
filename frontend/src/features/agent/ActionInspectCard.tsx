import { useState } from "react";
import { API_BASE } from "../../api/client";
import "./agentOs.css";

export interface ActionDiffItem {
  label: string;
  before?: string | null;
  after: string;
}

export interface KineticActionSpec {
  action_id: string;
  domain: string;
  title: string;
  summary: string;
  risk_tier: "low" | "medium" | "high";
  payload: Record<string, unknown>;
  rationale?: string;
}

interface PreviewResponse {
  preview_hash: string;
  summary: string;
  estimated_cost_usd?: number | null;
  changes: ActionDiffItem[];
  warnings: string[];
}

interface ReceiptResponse {
  action_id: string;
  status: string;
  execution_result?: Record<string, unknown> | null;
  execution_error?: string | null;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`);
  return data as T;
}

/** Ergonomic 1-Click (`low`) / 2-Click inline Inspect -> Confirm & Run (`medium`/`high`) Kinetic Action card. */
export function ActionInspectCard({
  action,
  onExecuted,
}: {
  action: KineticActionSpec;
  onExecuted?: (receipt: ReceiptResponse) => void;
}) {
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [receipt, setReceipt] = useState<ReceiptResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const needsInspect = action.risk_tier !== "low";

  async function inspect() {
    setBusy(true);
    setError(null);
    try {
      const data = await postJson<PreviewResponse>("/api/semantic/actions/preview", {
        action_id: action.action_id,
        payload: action.payload,
        rationale: action.rationale ?? action.summary,
      });
      setPreview(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function execute(previewHash?: string) {
    setBusy(true);
    setError(null);
    try {
      const data = await postJson<ReceiptResponse>("/api/semantic/actions/execute", {
        action_id: action.action_id,
        payload: action.payload,
        rationale: action.rationale ?? action.summary,
        preview_hash: previewHash ?? null,
      });
      setReceipt(data);
      onExecuted?.(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const link = typeof receipt?.execution_result?.link === "string" ? receipt.execution_result.link : null;

  return (
    <section
      className="ag-action-card"
      data-box={needsInspect && !receipt ? "decision" : undefined}
      aria-label={action.title}
    >
      <header className="ag-action-head">
        <div>
          <span className="ag-action-domain">{action.domain}</span>
          <h4>{action.title}</h4>
        </div>
        <span className={`ag-risk-pill ag-risk-${action.risk_tier}`}>
          {action.risk_tier === "low" ? "1-click" : `${action.risk_tier} · 2-click`}
        </span>
      </header>
      <p className="ag-action-summary">{preview?.summary ?? action.summary}</p>

      {preview && (
        <div className="ag-action-inspect">
          {preview.changes.length > 0 && (
            <table className="ag-diff-table">
              <thead>
                <tr><th>Field</th><th>Before</th><th>After</th></tr>
              </thead>
              <tbody>
                {preview.changes.map((c, i) => (
                  <tr key={i}>
                    <td>{c.label}</td>
                    <td className="ag-diff-before">{c.before ?? "—"}</td>
                    <td className="ag-diff-after">{c.after}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {preview.estimated_cost_usd != null && (
            <p className="ag-action-meta">Estimated cost: <b>${preview.estimated_cost_usd.toFixed(2)}</b></p>
          )}
          {preview.warnings.map((w, i) => (
            <p key={i} className="ag-action-warn" role="status">{w}</p>
          ))}
        </div>
      )}

      {error && <p className="ag-action-error" role="alert">{error}</p>}

      {receipt ? (
        <div className="ag-action-done" role="status">
          <span>Status: <b>{receipt.status}</b> ({receipt.action_id})</span>
          {receipt.execution_error && <span className="ag-action-error">{receipt.execution_error}</span>}
          {link && <a className="ag-action-link" href={link}>Open result</a>}
        </div>
      ) : (
        <div className="ag-action-foot">
          {!needsInspect ? (
            <button type="button" className="primary ag-btn" disabled={busy} onClick={() => void execute()}>
              {busy ? "Running…" : "Run now"}
            </button>
          ) : !preview ? (
            <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => void inspect()}>
              {busy ? "Inspecting…" : "Inspect changes"}
            </button>
          ) : (
            <>
              <button type="button" className="primary ag-btn" disabled={busy} onClick={() => void execute(preview.preview_hash)}>
                {busy ? "Executing…" : "Confirm & Run"}
              </button>
              <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => setPreview(null)}>
                Cancel
              </button>
            </>
          )}
        </div>
      )}
    </section>
  );
}
