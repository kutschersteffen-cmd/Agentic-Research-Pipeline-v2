import { useMemo, useState } from "react";
import {
  computeThemeConcentration,
  type ConcentrationExposure,
  type ConcentrationHolding,
} from "../lib/themeConcentration";

interface Props {
  portfolioName?: string;
  holdings?: ConcentrationHolding[];
  exposures?: ConcentrationExposure[];
}

function pct(n: number): string {
  return `${n.toFixed(1)}%`;
}

/** Cross-theme portfolio concentration view with Deduplicated vs. Raw Sum toggle (AC-10). */
export function ThemeConcentrationPanel({
  portfolioName = "Active portfolio",
  holdings = [],
  exposures = [],
}: Props) {
  const [mode, setMode] = useState<"deduplicated" | "raw">("deduplicated");
  const summary = useMemo(() => computeThemeConcentration(holdings, exposures), [holdings, exposures]);

  const activeHoldingWeight =
    mode === "deduplicated" ? summary.deduplicated_holding_weight_pct : summary.raw_sum_holding_weight_pct;
  const activeRevenueWeight =
    mode === "deduplicated" ? summary.deduplicated_revenue_weighted_pct : summary.raw_sum_revenue_weighted_pct;

  return (
    <section aria-label="Cross-theme portfolio concentration">
      <div className="toolbar">
        <h3>{portfolioName}</h3>
        <div role="group" aria-label="Concentration aggregation mode">
          <button
            type="button"
            aria-pressed={mode === "deduplicated"}
            onClick={() => setMode("deduplicated")}
          >
            Deduplicated
          </button>
          <button
            type="button"
            aria-pressed={mode === "raw"}
            onClick={() => setMode("raw")}
          >
            Raw Sum
          </button>
        </div>
      </div>

      {holdings.length === 0 ? (
        <p className="muted">No portfolio holdings loaded for cross-theme concentration.</p>
      ) : (
        <>
          <dl className="tl-detail-list">
            <dt>{mode === "deduplicated" ? "Deduplicated holding weight" : "Raw sum holding weight"}</dt>
            <dd className="mono">{pct(activeHoldingWeight)}</dd>
            <dt>{mode === "deduplicated" ? "Deduplicated revenue-weighted" : "Raw sum revenue-weighted"}</dt>
            <dd className="mono">{pct(activeRevenueWeight)}</dd>
            <dt>Unquantified weight (in denominator)</dt>
            <dd className="mono">
              {pct(summary.unquantified_weight_pct)} of {pct(summary.total_portfolio_weight_pct)}
            </dd>
            <dt>Overlapping issuers</dt>
            <dd className="mono">{summary.overlap_count}</dd>
          </dl>

          {summary.overlapping_issuers.length > 0 && (
            <div>
              <h4>Overlapping issuers</h4>
              <ul className="tg-links" aria-label="Overlapping issuers">
                {summary.overlapping_issuers.map((item) => (
                  <li key={item.company_id}>
                    <strong>{item.name}</strong> ({pct(item.weight_pct)}): {item.themes.join(" + ")} ·{" "}
                    {mode === "deduplicated"
                      ? `capped ${item.capped_exposure_pct}%`
                      : `raw ${item.raw_exposure_sum_pct}%`}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {summary.per_theme.length > 0 && (
            <table className="tl-table" aria-label="Concentration by theme">
              <thead>
                <tr>
                  <th>Theme</th>
                  <th>Matched</th>
                  <th>Holding wt</th>
                  <th>Rev-weighted</th>
                  <th>Unquantified</th>
                </tr>
              </thead>
              <tbody>
                {summary.per_theme.map((row) => (
                  <tr key={row.theme_id}>
                    <td>{row.theme_name}</td>
                    <td className="mono">{row.matched_issuers}</td>
                    <td className="mono">{pct(row.holding_weight_pct)}</td>
                    <td className="mono">{pct(row.revenue_weighted_pct)}</td>
                    <td className="mono">{pct(row.unquantified_weight_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </section>
  );
}
