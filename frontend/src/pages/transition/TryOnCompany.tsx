import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileLink } from "../../components/FileLink";
import { assessApi, oneDecimal, type CompanyDetail } from "../../lib/frameworkAssess";
import type { Scoring } from "../../lib/frameworks";
import { referenceLibraryApi } from "../../lib/referenceLibrary";
import { ScoreLine } from "./FrameworkCompanyTabs";

/** One what-if: the company's score line and rules with some component scores replaced. */
function WhatIf({ frameworkId, companyRef, scoring, base }: { frameworkId: string; companyRef: string; scoring: Scoring; base: CompanyDetail }) {
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [asked, setAsked] = useState<Record<string, number> | null>(null);
  const shown = (id: string) => typed[id] ?? String(base.components.find((c) => c.id === id)?.score ?? "");
  const run = () => setAsked(Object.fromEntries(scoring.components.map((c) => [c.id, shown(c.id)]).filter(([, v]) => v !== "").map(([id, v]) => [id, Number(v)])));
  const result = useQuery({
    queryKey: ["framework-what-if", frameworkId, companyRef, scoring, asked],
    queryFn: () => assessApi.tryScoring(frameworkId, companyRef, scoring, asked ?? {}),
    enabled: asked !== null,
    retry: false,
  });
  const d = result.data;
  return (
    <div className="ra-whatif-box" aria-label="Glass-Box What-If Scorecard">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <strong style={{ fontSize: 12.5 }}>What if these component scores were different? (nothing is stored)</strong>
        <button type="button" disabled={result.isFetching} onClick={run}>{result.isFetching ? "Evaluating…" : "Run What-If"}</button>
      </div>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        {scoring.components.map((c) => (
          <label key={c.id} className="field-label">
            {c.name} score
            <input type="number" min={0} max={100} step="any" value={shown(c.id)} onChange={(e) => setTyped({ ...typed, [c.id]: e.target.value })} />
          </label>
        ))}
      </div>
      {result.error && <p className="error-text" role="alert">{result.error.message}</p>}
      {d && (
        <div className="ra-whatif-result" aria-label="What-If result">
          <p><strong>{d.company}</strong>: Credibility {oneDecimal(d.credibility)} · Final {oneDecimal(d.final_score)} · Grade {d.grade ?? "—"}</p>
          <ul aria-label="What-If rules">
            {d.rules.map((r) => <li key={r.index}>{r.text} {r.fired ? "fired" : "did not fire"}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

/** `Try it on a company`: the live score line under the draft's scoring, a what-if on that company, and the Markdown / Print report. */
export function TryOnCompany({ frameworkId, scoring }: { frameworkId: string; scoring: Scoring }) {
  const [ref, setRef] = useState("");
  const [whatIfOpen, setWhatIfOpen] = useState(false);

  const companies = useQuery({ queryKey: ["framework-companies", frameworkId], queryFn: () => assessApi.companies(frameworkId) });
  const tried = useQuery({
    queryKey: ["framework-try", frameworkId, ref, scoring],
    queryFn: () => assessApi.tryScoring(frameworkId, ref, scoring),
    enabled: ref !== "",
    retry: false,
  });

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
      {ref && whatIfOpen && tried.data && <WhatIf frameworkId={frameworkId} companyRef={ref} scoring={scoring} base={tried.data} />}
    </section>
  );
}
