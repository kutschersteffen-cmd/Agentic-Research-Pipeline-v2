import { useState } from "react";
import { Failure, Field } from "../../theme-builder/parts";

/** "Continue run" after a stop for cost: asks for a new limit, and starts only with one above what the run has cost. */
export function ContinueRun({ cost, limit, busy, error, onContinue, onCancel }: {
  cost: number; limit: number | null; busy: boolean; error: unknown; onContinue: (limit: number) => void; onCancel: () => void;
}) {
  const [text, setText] = useState(String(Math.ceil((limit ?? cost) * 2) || 1));
  const value = Number(text);
  const ok = text.trim() !== "" && Number.isFinite(value) && value > cost;
  return (
    <form className="tb-note" aria-label="Continue run" onSubmit={(e) => { e.preventDefault(); if (ok) onContinue(value); }}>
      <Field label="New cost limit in USD"><input type="number" min={0} step="any" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} aria-describedby="run-limit-hint" /></Field>
      <p id="run-limit-hint" className="muted">The run has cost {cost.toFixed(2)} USD so far. The new limit has to be higher.</p>
      <Failure of={error} />
      <div className="tb-actions">
        <button type="submit" disabled={!ok || busy} aria-busy={busy}>Continue run</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
