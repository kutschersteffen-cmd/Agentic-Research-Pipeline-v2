import { useState, type FormEvent } from "react";
import { apiMessage } from "../../../../lib/apiError";
import type { components } from "../../../../api/schema.gen";
import { downloadTemplate, TEMPLATE_URL, uploadSource } from "./api";
import { Labeled } from "./Labeled";
import { DayField } from "../../../../components/DayField";
import { Icon } from "../../../../components/Icon";
import { GAP } from "../../../../lib/gap";

type View = components["schemas"]["BenchmarkView"];
const PROVIDERS = [["msci", "MSCI"], ["iss", "ISS"], ["tpi", "TPI"], ["other", "Other"]] as const;

/** Step 1: the provider's file, and what the upload found. */
export function SourceStep({ bm, canEdit, onChange }: { bm: View; canEdit: boolean; onChange: (v: View) => void }) {
  const [provider, setProvider] = useState(bm.provider ?? "msci");
  const [providerName, setProviderName] = useState(bm.provider === "other" ? (bm.provider_name ?? "") : "");
  const [periodEnd, setPeriodEnd] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const up = bm.upload;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      onChange(await uploadSource(bm.benchmark_id, { provider, providerName, periodEnd, file }));
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="defs-bench-step">
      <form className="defs-bench-form" onSubmit={submit}>
        <Labeled label="Provider">
          {(id) => (
            <select id={id} value={provider} disabled={!canEdit || busy} onChange={(e) => setProvider(e.target.value)}>
              {PROVIDERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          )}
        </Labeled>
        {provider === "other" && (
          <Labeled label="Provider name">
            {(id) => (
              <input id={id} value={providerName} disabled={!canEdit || busy} onChange={(e) => setProviderName(e.target.value)} />
            )}
          </Labeled>
        )}
        <Labeled label="File">
          {(id) => (
            <input id={id} type="file" accept=".csv,.xlsx" disabled={!canEdit || busy} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          )}
        </Labeled>
        <Labeled label="Period end (if the file has none)">
          {(id) => (
            <DayField id={id} value={periodEnd} disabled={!canEdit || busy} onChange={setPeriodEnd} />
          )}
        </Labeled>
        {canEdit && <button type="submit" disabled={busy || !file} aria-busy={busy}><Icon name="Upload" />Upload</button>}
        <a href={TEMPLATE_URL} onClick={(e) => { e.preventDefault(); void downloadTemplate().catch((err: Error) => setError(apiMessage(err))); }}>
          Download the template
        </a>
      </form>
      <p className="muted">Provider values are stored under their own fields and never replace ARP values.</p>
      {error && <p className="error-text" role="alert">{error}</p>}
      {up && (
        <>
          <p role="status">
            {up.rows} {up.rows === 1 ? "row" : "rows"}, {up.metrics.length} {up.metrics.length === 1 ? "data point" : "data points"}, {up.matched} of {up.issuers} {up.issuers === 1 ? "company" : "companies"} matched.{up.unchanged ? " Same file as before." : ""}
          </p>
          {up.unmatched.length > 0 && (
            <details open>
              <summary>Not in the company register ({up.unmatched.length})</summary>
              <ul>
                {up.unmatched.map((u, i) => (
                  <li key={`${u.isin ?? u.cik ?? u.lei ?? u.name}-${i}`}>{[u.isin, u.cik, u.lei, u.name].filter(Boolean).join(GAP)}</li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}
