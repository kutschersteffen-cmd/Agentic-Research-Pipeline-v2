import { useState } from "react";
import type { components } from "../../../../api/schema.gen";
import { apiMessage } from "../../../../lib/apiError";
import { flowHref } from "../../../../lib/argusFlow";
import { openInArgus } from "./api";
import { benchmarkHref } from "./format";
import { Labeled } from "./Labeled";

type View = components["schemas"]["BenchmarkView"];
const years = (bm: View) => [...new Set(bm.period_ends.map((d) => Number(d.slice(0, 4))))].sort((a, b) => b - a);

/** Step 3: one Argus flow per reporting year, and the runs started from this benchmark. */
export function RunStep({ bm, canEdit, schemaName }: { bm: View; canEdit: boolean; schemaName: (id: string | null) => string }) {
  const options = years(bm);
  const [year, setYear] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picked = year ?? options[0] ?? null;

  async function open() {
    if (picked === null) return;
    setBusy(true);
    setError(null);
    try {
      const { flow_id } = await openInArgus(bm.benchmark_id, picked);
      window.location.hash = flowHref(flow_id, 2).slice(1);
    } catch (err) {
      setError(apiMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="defs-bench-step">
      {canEdit && (
        <div className="defs-bench-form">
          <Labeled label="Reporting year">
            {(id) => (
              <select id={id} value={picked ?? ""} disabled={busy || options.length === 0} onChange={(e) => setYear(Number(e.target.value))}>
                {options.map((y) => <option key={y} value={y}>{y}</option>)}
              </select>
            )}
          </Labeled>
          <button type="button" disabled={busy || picked === null || !bm.schema_id} aria-busy={busy} onClick={() => void open()}>Open in Argus</button>
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      {canEdit && !bm.schema_id && <p className="muted">Pick a schema first. <a href={benchmarkHref(bm.benchmark_id, 2)}>Go to step 2</a></p>}
      <p className="muted">Find the documents and pick a settings profile in Argus. The run appears here once it starts.</p>
      {bm.runs.length > 0 && (
        <div className="table-wrap">
          <table className="data-table stack-on-phone" aria-label="Runs">
            <thead>
              <tr>{["Reporting year", "Schema", "Profile", "Status", "Started"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
            </thead>
            <tbody>
              {bm.runs.map((r) => (
                <tr key={r.flow_id}>
                  <td data-label="Reporting year"><a href={flowHref(r.flow_id, r.step)}>{r.reporting_year ?? "–"}</a></td>
                  <td data-label="Schema">{r.schema_id ? `${schemaName(r.schema_id)} v${r.schema_version ?? "?"}` : "–"}</td>
                  <td data-label="Profile">{r.profile ?? "default"}</td>
                  <td data-label="Status">{r.status ?? "–"}</td>
                  <td data-label="Started">{r.created_at ? r.created_at.slice(0, 16).replace("T", " ") : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
