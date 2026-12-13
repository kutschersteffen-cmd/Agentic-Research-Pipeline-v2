import { BarChart } from "../../components/BarChart";
import { LineChart, ScatterChart } from "../../components/AnalyticsCharts";
import { coverageLine, formatValue, groupLabel, measureHeader, scatterPoints, type Analytics, type Series, type Show } from "../../lib/portfolioAnalytics";

/** What the Analytics tab draws for the chosen display: a table, bars, a scatter or one line per portfolio. */
export function AnalyticsOutput({ show, analytics, series, ruleNames }: { show: Show; analytics?: Analytics; series?: Series; ruleNames?: Record<string, string> }) {
  if (show === "series") {
    if (!series) return null;
    if (series.points.every((p) => Object.values(p.values).every((v) => v === null))) return <p className="muted">No values for this measure in these months.</p>;
    return <LineChart labels={series.labels} points={series.points} unit={series.unit} />;
  }
  if (!analytics) return null;
  if (analytics.rows.length === 0) return <p className="muted">{ruleNames ? "No company meets these rules." : "No holdings in this scope."}</p>;
  const [first] = analytics.metrics;
  if (show === "bars") {
    const data = analytics.rows.filter((r) => r.values[first.metric_id] !== null).slice(0, 12).map((r) => ({ label: r.label, value: r.values[first.metric_id] as number }));
    return (
      <>
        <p className="help-text">{measureHeader(first)}</p>
        <BarChart data={data} valueFormatter={formatValue} />
      </>
    );
  }
  if (show === "scatter") {
    const { points, left } = scatterPoints(analytics);
    const [x, y] = analytics.metrics;
    return (
      <>
        <ScatterChart points={points} xLabel={measureHeader(x)} yLabel={measureHeader(y)} />
        {left > 0 && <p className="muted">{left} rows without both values.</p>}
      </>
    );
  }
  return (
    <>
      <div className="table-wrap">
        <table className="data-table analytics-table">
          <thead>
            <tr>
              <th>{groupLabel(analytics.group_by)}</th>
              {analytics.metrics.map((m) => <th key={m.metric_id} className="num">{measureHeader(m)}</th>)}
              {ruleNames && <th>Matched</th>}
            </tr>
          </thead>
          <tbody>
            {analytics.rows.map((r) => (
              <tr key={r.key}>
                <td>{analytics.group_by === "company_id" && r.label !== "Unresolved" ? <a href={`#/companies/${encodeURIComponent(r.key)}`}>{r.label}</a> : r.label}</td>
                {analytics.metrics.map((m) => <td key={m.metric_id} className="num">{formatValue(r.values[m.metric_id])}</td>)}
                {ruleNames && <td>{r.matched_rule_ids.map((id) => ruleNames[id] ?? id).join(", ")}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="help-text">{coverageLine(analytics.metrics)}</p>
    </>
  );
}
