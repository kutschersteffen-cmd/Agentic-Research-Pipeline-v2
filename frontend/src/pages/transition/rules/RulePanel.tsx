import { useState } from "react";
import { screenRulesApi, type ScreenRule } from "../../../lib/screenRules";
import type { Me } from "../../../lib/reviewKeys";
import type { AlertRule } from "../../../types";

export type Row = { id: string; name: string; condition: string; state: string } & (
  | { kind: "alert"; rule: AlertRule }
  | { kind: "screen"; rule: ScreenRule }
);

/** The side panel of a rule: what it says, who made and ratified it, and what the viewer may do with it. */
export function RulePanel({ row, me, canWrite, onClose, onChanged }: { row: Row; me: Me | null; canWrite: boolean; onClose: () => void; onChanged: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<unknown>, closes: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      onChanged();
      if (closes) onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const screen = row.kind === "screen" ? row.rule : null;
  const draft = screen?.status === "draft";
  return (
    <aside className="rules-panel" aria-label={`Rule ${row.name}`}>
      <div className="rules-panel-head">
        <h2>{row.name}</h2>
        <button type="button" className="secondary" onClick={onClose}>Close</button>
      </div>
      <dl>
        <dt>Condition</dt><dd>{row.condition}</dd>
        <dt>Kind</dt><dd>{row.kind === "alert" ? "Alert" : "Screen"}</dd>
      </dl>
      {screen && <p>Author {screen.author}</p>}
      {screen?.ratified_by && <p>Ratified by {screen.ratified_by}</p>}
      {draft && (
        <div className="rules-actions">
          {me?.role === "approver" && screen.author !== me.user_id && <button type="button" disabled={busy} onClick={() => act(() => screenRulesApi.ratify(screen), false)}>Ratify</button>}
          {canWrite && <button type="button" className="secondary" disabled={busy} onClick={() => act(() => screenRulesApi.remove(screen), true)}>Delete</button>}
        </div>
      )}
      {row.kind === "alert" && <a href="#/portfolio-monitoring/monitoring">Edit in Alerts</a>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </aside>
  );
}
