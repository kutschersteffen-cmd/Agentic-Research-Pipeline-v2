import { useState } from "react";
import { SCREEN_COMPARATORS, screenRulesApi, useCatalogMetrics, type ScreenRule } from "../../../lib/screenRules";

/** `New screen rule`: one catalog metric, a comparator and a threshold. A refusal shows the server's detail. */
export function NewScreenRule({ onSaved }: { onSaved: () => void }) {
  const { metrics } = useCatalogMetrics();
  const [shown, setShown] = useState(false);
  const [name, setName] = useState("");
  const [picked, setPicked] = useState("");
  const [comparator, setComparator] = useState<ScreenRule["comparator"]>("gt");
  const [threshold, setThreshold] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const metricId = picked || metrics[0]?.id || "";

  const save = async () => {
    if (threshold.trim() === "" || !Number.isFinite(Number(threshold))) {
      setError("Enter a number for the threshold.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await screenRulesApi.create({ name, metric_id: metricId, comparator, threshold: Number(threshold) });
      setName("");
      setThreshold("");
      setShown(false);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!shown) return <div className="rules-new"><button type="button" aria-expanded="false" onClick={() => setShown(true)}>New screen rule</button></div>;
  return (
    <form className="rules-new rules-form" aria-label="New screen rule" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <label className="field-label">Name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label className="field-label">Measure
        <select value={metricId} onChange={(e) => setPicked(e.target.value)}>
          {metrics.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
      </label>
      <label className="field-label">Comparator
        <select value={comparator} onChange={(e) => setComparator(e.target.value as ScreenRule["comparator"])}>
          {SCREEN_COMPARATORS.map(([id, sign]) => <option key={id} value={id}>{sign}</option>)}
        </select>
      </label>
      <label className="field-label">Threshold<input type="number" step="any" value={threshold} onChange={(e) => setThreshold(e.target.value)} /></label>
      <div className="rules-form-actions">
        <button type="submit" disabled={busy}>Save</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => setShown(false)}>Cancel</button>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </form>
  );
}
