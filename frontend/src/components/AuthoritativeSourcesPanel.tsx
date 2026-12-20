import { useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { errorDetail } from "../lib/themeLayers";

type Candidate = components["schemas"]["SourceCandidate"];

interface Props {
  themeName: string;
  selectedSources: string[];
  onToggleSource: (sourceName: string) => void;
}

/** Discovers authoritative reference sources for Step 1 and lets analysts inspect provenance and toggle inclusion (AC-27). */
export function AuthoritativeSourcesPanel({ themeName, selectedSources, onToggleSource }: Props) {
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [inspectedId, setInspectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [searched, setSearched] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function discover() {
    setBusy(true);
    setError(null);
    try {
      const data = unwrap(
        await typedApi.POST("/api/rd-lab/authority-sources/discover", {
          body: { theme_name: themeName, max_candidates: 10, rank: false },
        }),
      );
      setCandidates(data.candidates);
      setInspectedId(data.candidates[0] ? (data.candidates[0].candidate_id ?? data.candidates[0].url) : null);
      setSearched(true);
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }

  const inspected = candidates.find((c) => (c.candidate_id ?? c.url) === inspectedId) ?? null;

  return (
    <section aria-label="Authoritative sources">
      <h3>Authoritative sources</h3>
      <p className="muted">
        Discover official taxonomies, IEA/IRENA reports, and standards-body definitions to ground this theme.
      </p>
      <p>
        <button type="button" onClick={discover} disabled={busy || !themeName.trim()}>
          {busy ? "Discovering sources…" : "Discover authoritative sources"}
        </button>
      </p>
      {error && (
        <p className="error-text" role="alert">
          Source discovery failed: {error}
        </p>
      )}
      {searched && candidates.length === 0 && !error && (
        <p className="muted">No authoritative sources found for {themeName}.</p>
      )}
      {candidates.length > 0 && (
        <ul className="tl-sources-list" aria-label="Discovered authoritative sources">
          {candidates.map((c) => {
            const cid = c.candidate_id ?? c.url;
            const included = selectedSources.includes(c.name);
            return (
              <li key={cid}>
                <button
                  type="button"
                  aria-pressed={inspectedId === cid}
                  onClick={() => setInspectedId(cid)}
                >
                  {c.name}
                </button>
                {c.authority_score != null && (
                  <span className="mono">{Math.round(c.authority_score * 100)}%</span>
                )}
                <button
                  type="button"
                  aria-pressed={included}
                  onClick={() => onToggleSource(c.name)}
                >
                  {included ? "Included" : "Include"}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {inspected && (
        <article aria-label="Source preview">
          <h4>{inspected.name}</h4>
          <p className="muted">{inspected.url}</p>
          {inspected.authority_reasoning && <p>{inspected.authority_reasoning}</p>}
          <p>{inspected.snippet || "No excerpt returned for this source."}</p>
        </article>
      )}
    </section>
  );
}
