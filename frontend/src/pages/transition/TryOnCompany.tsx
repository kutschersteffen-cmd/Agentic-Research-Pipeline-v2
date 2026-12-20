import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { assessApi } from "../../lib/frameworkAssess";
import type { Scoring } from "../../lib/frameworks";
import { FileLink } from "../../components/FileLink";
import { referenceLibraryApi } from "../../lib/referenceLibrary";
import { ScoreLine } from "./FrameworkCompanyTabs";

/** `Try it on a company`: live score line + ephemeral Glass-Box What-If Scorecard & Markdown/Print Executive Report. */
export function TryOnCompany({ frameworkId, scoring }: { frameworkId: string; scoring: Scoring }) {
  const [ref, setRef] = useState("");
  const [whatIfOpen, setWhatIfOpen] = useState(false);
  const [overrideText, setOverrideText] = useState('{"ambition": 85, "levers": 75, "resources": 60, "governance": 80, "delivery": 70}');
  const [parseError, setParseError] = useState<string | null>(null);

  const companies = useQuery({ queryKey: ["framework-companies", frameworkId], queryFn: () => assessApi.companies(frameworkId) });
  const tried = useQuery({
    queryKey: ["framework-try", frameworkId, ref, scoring],
    queryFn: () => assessApi.tryScoring(frameworkId, ref, scoring),
    enabled: ref !== "",
    retry: false,
  });

  const whatIfMutation = useMutation({
    mutationFn: (overrides: Record<string, unknown>) => referenceLibraryApi.whatIf(frameworkId, ref, overrides, scoring),
  });

  const runWhatIf = () => {
    try {
      const parsed = JSON.parse(overrideText) as Record<string, unknown>;
      setParseError(null);
      whatIfMutation.mutate(parsed);
    } catch {
      setParseError("What-If overrides must be valid JSON (e.g. {\"ambition\": 85}).");
    }
  };

  const evalRes = whatIfMutation.data;

  return (
    <section className="card ti-card try-company">
      <div style={{ display: "flex", alignItems: "end", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <label className="field-label">
          Try it on a company
          <select value={ref} onChange={(e) => setRef(e.target.value)}>
            <option value="">Choose a company</option>
            {companies.data?.companies.map((c) => <option key={c.issuer_ref} value={c.issuer_ref}>{c.company}</option>)}
          </select>
        </label>
        {ref && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="secondary" onClick={() => setWhatIfOpen((v) => !v)}>
              {whatIfOpen ? "Hide What-If" : "Glass-Box What-If"}
            </button>
            <FileLink className="button-link secondary" url={referenceLibraryApi.reportMdUrl(frameworkId, ref)} name={`${frameworkId}-${ref}-report.md`}>
              Export Report (.md)
            </FileLink>
            <button type="button" className="secondary" onClick={() => window.print()}>Print / PDF</button>
          </div>
        )}
      </div>

      {tried.error && <p className="error-text" role="alert">{tried.error.message}</p>}
      {tried.data && <ScoreLine d={tried.data} />}

      {ref && whatIfOpen && (
        <div className="ra-whatif-box" aria-label="Glass-Box What-If Scorecard">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <strong style={{ fontSize: 12.5 }}>Ephemeral What-If Overrides (does not mutate Argus facts)</strong>
            <button type="button" disabled={whatIfMutation.isPending} onClick={runWhatIf}>
              {whatIfMutation.isPending ? "Evaluating…" : "Run What-If"}
            </button>
          </div>
          <textarea
            aria-label="What-If JSON overrides"
            rows={3}
            value={overrideText}
            onChange={(e) => setOverrideText(e.target.value)}
            style={{ width: "100%", fontFamily: "var(--font-mono, monospace)", fontSize: 12 }}
          />
          {parseError && <p className="error-text" role="alert">{parseError}</p>}
          {whatIfMutation.isError && <p className="error-text" role="alert">{(whatIfMutation.error as Error).message}</p>}

          {evalRes && (
            <div className="ra-whatif-result">
              <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "baseline" }}>
                <span><strong>What-If Score:</strong> {evalRes.final_score}{evalRes.scale_unit}</span>
                <span><strong>Grade:</strong> {evalRes.grade}</span>
                <span><strong>Architecture:</strong> {evalRes.architecture} ({evalRes.paradigm})</span>
                {evalRes.next_band_gap != null && <span className="muted">Gap to next band: +{evalRes.next_band_gap}{evalRes.scale_unit}</span>}
              </div>

              {(evalRes.mandatory_breaches ?? []).length > 0 && (
                <p className="error-text" style={{ margin: "6px 0 0" }}>
                  Mandatory breaches: {(evalRes.mandatory_breaches ?? []).join(", ")}
                </p>
              )}

              {(evalRes.paradigm_comparison ?? []).length > 0 && (
                <table className="data-table" aria-label="5-Paradigm Stress Test" style={{ marginTop: 8 }}>
                  <thead><tr><th>Paradigm</th><th>Score</th><th>Grade</th><th>Behavior</th></tr></thead>
                  <tbody>
                    {(evalRes.paradigm_comparison ?? []).map((p) => (
                      <tr key={p.paradigm}>
                        <td><strong>{p.paradigm}</strong></td>
                        <td>{p.score}</td>
                        <td>{p.grade}</td>
                        <td>{p.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {(evalRes.staged_staircase ?? []).length > 0 && (
                <ul aria-label="Staged Staircase" style={{ margin: "8px 0 0", paddingLeft: 18, fontSize: 12 }}>
                  {(evalRes.staged_staircase ?? []).map((st) => (
                    <li key={st.stage}>
                      Stage {st.stage}: {st.passed}/{st.total} ({st.pct}%) — {st.unlocked ? "UNLOCKED" : `LOCKED (blockers: ${st.blockers.join(", ") || "prior stage"})`}
                    </li>
                  ))}
                </ul>
              )}

              {(evalRes.glass_box_trace ?? []).length > 0 && (
                <ul aria-label="Glass-Box Trace" style={{ margin: "8px 0 0", paddingLeft: 18, fontSize: 11.5, fontFamily: "var(--font-mono, monospace)" }}>
                  {(evalRes.glass_box_trace ?? []).map((line, i) => <li key={i}>{line}</li>)}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
