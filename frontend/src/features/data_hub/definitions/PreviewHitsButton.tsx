import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import type { PreviewHits } from "../../../types";

/** `Preview hits` next to a field's search terms: how many indexed passages of the version's proposed trial sample
 * those terms (as typed, unsaved) hit. `version` is undefined for a draft that is not saved yet. */
export function PreviewHitsButton({ schemaId, version, keywords, docTypes }: {
  schemaId: string; version: number | undefined; keywords: string[]; docTypes: string[];
}) {
  const [hits, setHits] = useState<{ result: PreviewHits; of: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const sample = useQuery({ queryKey: ["schema-trial-sample", schemaId, version], queryFn: () => api.trialSample(schemaId, version ?? 1), enabled: version !== undefined });
  const ids = (sample.data?.companies ?? []).map((c) => c.company_id);
  const names = new Map((sample.data?.companies ?? []).map((c) => [c.company_id, c.name]));

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setHits({ result: await api.previewHits(keywords, ids, docTypes), of: ids.length });
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const none = version === undefined ? "Save this draft as a version to preview hits." : sample.isSuccess && ids.length === 0 ? "No indexed companies to preview." : null;
  return (
    <section className="defs-preview" aria-label="Search-term preview">
      <h4>Check the search terms</h4>
      <button type="button" className="secondary" disabled={busy || none !== null || !sample.isSuccess} onClick={() => void run()}>Preview hits</button>
      {none && <span className="muted">{none}</span>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {hits && (
        <div role="status">
          <p>{hits.result.chunks} passages in {hits.result.companies_with_hits} of {hits.of} companies</p>
          {hits.result.companies_without_hits.length > 0 && (
            <p className="muted">Without hits: {hits.result.companies_without_hits.map((id) => names.get(id) ?? id).join(", ")}</p>
          )}
          <ul className="defs-samples">
            {hits.result.samples.map((s) => (
              <li key={`${s.doc_id}:${s.page}:${s.text}`}><small>{names.get(s.company_id) ?? s.company_id} · page {s.page}</small> {s.text}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
