import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import type { PreviewHits } from "../../../types";

const MAX_TERMS = 40; // what the endpoint takes
const SAMPLE_CHARS = 300; // what the endpoint cuts a sample to

/** `Preview hits` next to a field's search terms: how many indexed passages of the version's proposed trial sample
 * those terms (as typed, unsaved) hit. `version` is undefined for a draft that is not saved yet. */
export function PreviewHitsButton({ schemaId, version, keywords, docTypes, exclude = [] }: {
  schemaId: string; version: number | undefined; keywords: string[]; docTypes: string[]; exclude?: string[];
}) {
  const [hits, setHits] = useState<{ result: PreviewHits; of: number; terms: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const sample = useQuery({ queryKey: ["schema-trial-sample", schemaId, version], queryFn: () => api.trialSample(schemaId, version ?? 1), enabled: version !== undefined, staleTime: 300_000 });
  const ids = (sample.data?.companies ?? []).map((c) => c.company_id);
  const names = new Map((sample.data?.companies ?? []).map((c) => [c.company_id, c.name]));

  const sent = keywords.slice(0, MAX_TERMS);
  const terms = JSON.stringify([sent, docTypes, exclude]);

  async function run() {
    setBusy(true);
    setError(null);
    setHits(null);
    try {
      setHits({ result: await (exclude.length ? api.previewHits(sent, ids, docTypes, exclude.slice(0, MAX_TERMS)) : api.previewHits(sent, ids, docTypes)), of: ids.length, terms });
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const none = version === undefined ? "Save this draft as a version to preview hits."
    : keywords.length === 0 ? "Add a search term to preview hits."
    : sample.isSuccess && ids.length === 0 ? "No indexed companies to preview." : null;
  const shown = hits?.terms === terms ? hits : null; // a result belongs to the terms it was run with
  return (
    <section className="defs-preview" aria-label="Search-term preview">
      <h4>Check the search terms</h4>
      <button type="button" className="secondary" disabled={busy || none !== null || !sample.isSuccess} onClick={() => void run()}>Preview hits</button>
      {none && <span className="muted">{none}</span>}
      {keywords.length > MAX_TERMS && <span className="muted">Previewing the first {MAX_TERMS} of {keywords.length} search terms.</span>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {shown && (
        <div role="status">
          <p>{shown.result.chunks} passages in {shown.result.companies_with_hits} of {shown.of} companies</p>
          {shown.result.excluded > 0 && <p className="muted">{shown.result.excluded} more left out by the excluded keywords</p>}
          {shown.result.companies_without_hits.length > 0 && (
            <p className="muted">Without hits: {shown.result.companies_without_hits.map((id) => names.get(id) ?? id).join(", ")}</p>
          )}
          <ul className="defs-samples">
            {shown.result.samples.map((s) => (
              <li key={`${s.doc_id}:${s.page}:${s.text}`}><small>{names.get(s.company_id) ?? s.company_id} · page {s.page}</small> {s.text}{s.text.length >= SAMPLE_CHARS && "…"}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
