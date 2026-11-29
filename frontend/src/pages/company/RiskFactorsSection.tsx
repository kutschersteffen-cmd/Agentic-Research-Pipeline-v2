import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { CompanyRiskFactors } from "../../types";
import { riskMeta, themeLabel, themeOptions } from "./riskFactors";

/** The 10-K's Item 1A risks (`arp risk-view import`), below Transition. Renders nothing once loaded without risks. */
export function RiskFactorsSection({ companyRef, onOpenTrail }: { companyRef: string; onOpenTrail: (factId: number, el: HTMLElement) => void }) {
  const [data, setData] = useState<CompanyRiskFactors | null>(null);
  const [error, setError] = useState("");
  const [theme, setTheme] = useState("");

  useEffect(() => {
    api.getCompanyRiskFactors(companyRef).then(setData, (err: Error) => setError(err.message));
  }, [companyRef]);

  if (data && data.risks.length === 0) return null;
  const shown = data ? data.risks.filter((r) => !theme || r.theme === theme) : [];
  return (
    <section className="page-body risk-factors" aria-labelledby="risk-factors-heading">
      <h2 id="risk-factors-heading">Risk factors</h2>
      {error && <p className="error-text" role="alert">{error}</p>}
      {!data && !error && <p className="muted" role="status">Loading…</p>}
      {data && (
        <>
          <p className="muted company-meta">
            {riskMeta(data)}
            {data.filing?.source_url && (
              <>
                {" · "}
                <a href={data.filing.source_url} target="_blank" rel="noopener">Open 10-K on sec.gov</a>
              </>
            )}
          </p>
          <form className="inline-fields company-filters" onSubmit={(e) => e.preventDefault()}>
            <label className="field-label inline-label">
              Theme
              <select value={theme} onChange={(e) => setTheme(e.target.value)}>
                <option value="">All themes ({data.risks.length})</option>
                {themeOptions(data.risks).map((t) => <option key={t.key} value={t.key}>{t.label} ({t.count})</option>)}
              </select>
            </label>
          </form>
          <ol className="risk-list">
            {shown.map((r) => (
              <li key={r.fact_id}>
                <p className="risk-heading">“{r.heading}”</p>
                <p className="muted risk-theme">{r.category ? `${themeLabel(r.theme)} · ${r.category}` : themeLabel(r.theme)}</p>
                {r.mitigations.map((mt) => (
                  <p key={mt.fact_id} className="risk-mitigation">Mitigation: “{mt.quote}”</p>
                ))}
                <button type="button" className="link-button" aria-label={`Trail of risk ${r.risk_id}`} onClick={(e) => onOpenTrail(r.fact_id, e.currentTarget)}>
                  Trail
                </button>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}
