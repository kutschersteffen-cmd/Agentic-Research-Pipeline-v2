import type { RepeatOffenderItemOut, RepeatOffendersOut } from "./analyticsApi";

const C_GREEN = "#1E6B4B";
const C_RED = "#B8434A";
const C_PETROL = "#2E9AA6";

export function RepeatOffendersWidget({
  data,
  loading,
  dateRange = "2023–2026",
  onSelectCompany,
}: {
  data?: RepeatOffendersOut;
  loading: boolean;
  dateRange?: string;
  onSelectCompany: (companyName: string) => void;
}) {
  const items: RepeatOffenderItemOut[] = data?.items ?? [];
  const rate = data?.remediation_rate_pct ?? 0;

  return (
    <article className="vs-card vs-span-2">
      <header className="vs-card-head">
        <div className="vs-card-title">
          <h3>
            Portfolio-Wide Repeat Offenders &amp; Remediation Rate
            <span className="vs-cnt">{dateRange}{data ? ` · ${data.total_repeat_offenders} recurring` : ""}</span>
          </h3>
          <p>
            Issuers voted against for the exact same DWS guideline across 2+ years · click any issuer to open Company Analysis
          </p>
        </div>
        {data && (
          <div className="vs-card-actions" style={{ gap: 14 }}>
            <span className="vs-mono" style={{ fontSize: 12, color: C_GREEN, fontWeight: 700 }}>
              Remediation Rate: {rate.toFixed(1)}% ({data.remediated_count}/{data.evaluated_transitions})
            </span>
          </div>
        )}
      </header>
      <div className="vs-card-body" style={{ minHeight: 160 }}>
        {loading && <p className="vs-muted">Scanning multi-year guideline recurrence &amp; remediation transitions…</p>}
        {!loading && items.length === 0 && (
          <p className="vs-muted">No repeat-offender guideline streaks found under the active filter scope.</p>
        )}
        {!loading && items.length > 0 && (
          <div style={{ maxHeight: 320, overflowY: "auto", overflowX: "auto" }}>
            <table className="pb-rows vs-table">
              <thead>
                <tr>
                  <th>Company</th>
                  <th>Sector / Market</th>
                  <th>DWS Guideline</th>
                  <th className="vs-num">Streak</th>
                  <th>Years</th>
                  <th>Status</th>
                  <th>Latest Rationale</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row, idx) => {
                  const isRemediated = row.status.toLowerCase() === "remediated";
                  return (
                    <tr
                      key={`${row.company_name}-${row.policy_clause}-${idx}`}
                      onClick={() => onSelectCompany(row.company_name)}
                      style={{ cursor: "pointer" }}
                      title={`Open Company Analysis for ${row.company_name}`}
                    >
                      <td><strong>{row.company_name}</strong></td>
                      <td className="vs-muted">
                        {[row.sector, row.country].filter(Boolean).join(" · ") || "—"}
                      </td>
                      <td className="vs-mono" style={{ color: C_PETROL, fontWeight: 600 }}>
                        §{row.policy_clause}
                      </td>
                      <td className="vs-num vs-mono" style={{ fontWeight: 700, color: isRemediated ? C_GREEN : C_RED }}>
                        {row.streak_years}y
                      </td>
                      <td className="vs-mono vs-muted">{(row.years ?? []).join(", ")}</td>
                      <td className="vs-mono" style={{ fontWeight: 700, color: isRemediated ? C_GREEN : C_RED }}>
                        {row.status}
                      </td>
                      <td className="vs-muted">{row.latest_rationale || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </article>
  );
}
