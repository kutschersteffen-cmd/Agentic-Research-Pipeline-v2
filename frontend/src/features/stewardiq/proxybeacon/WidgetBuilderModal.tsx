import { useState } from "react";
import type { WidgetSpec } from "./analyticsApi";

const CHART_TYPES: { value: NonNullable<WidgetSpec["chart_type"]>; label: string }[] = [
  { value: "hbar", label: "Horizontal Ranking Bar (+ Extra Columns)" },
  { value: "bar", label: "Vertical / Grouped Bar Chart" },
  { value: "donut", label: "Donut / Composition Ring" },
  { value: "line", label: "Trend / Multi-Series Line" },
  { value: "stacked", label: "Stacked Composition Bar" },
  { value: "table", label: "Multi-Column Data Table" },
];

const DIMENSIONS: { value: WidgetSpec["dimension"]; label: string }[] = [
  { value: "year", label: "Calendar Year (2023–2026)" },
  { value: "month", label: "Month (Proxy Seasonality)" },
  { value: "country", label: "Issuer Country / Market" },
  { value: "meeting_type", label: "Meeting Type" },
  { value: "fund_family", label: "Legal Entity / Fund Family" },
  { value: "fund_name", label: "Individual DWS Fund" },
  { value: "esg_pillar", label: "E / S / G Pillar" },
  { value: "sponsor", label: "Sponsor (Management vs Shareholder)" },
  { value: "proposal_category", label: "Proposal Category (Climate, Say on Pay, SH…)" },
  { value: "dws_vote", label: "DWS Vote Decision" },
  { value: "policy_clause", label: "DWS Policy Clause (§)" },
  { value: "company_name", label: "Issuer / Company" },
  { value: "voting_policy", label: "Voting Policy Track" },
];

const METRICS: { value: WidgetSpec["metric"]; label: string }[] = [
  { value: "unique_meetings", label: "Unique Meetings" },
  { value: "fund_meetings", label: "Fund × Meetings" },
  { value: "proposals", label: "Proposals" },
  { value: "votable_proposals", label: "Votable Proposals" },
  { value: "for_rate", label: "Support (FOR %)" },
  { value: "dissent_count", label: "Votes Against Mgmt" },
  { value: "dissent_rate", label: "Dissent Rate (%)" },
  { value: "with_rationale", label: "With Rationale" },
  { value: "share_pct", label: "Share (%)" },
];

export function WidgetBuilderModal({
  initial,
  onSave,
  onClose,
}: {
  initial?: WidgetSpec;
  onSave: (widget: WidgetSpec) => void;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(initial?.title ?? "Custom Multi-Column Widget");
  const [subtitle, setSubtitle] = useState(initial?.subtitle ?? "");
  const [chartType, setChartType] = useState<NonNullable<WidgetSpec["chart_type"]>>(initial?.chart_type ?? "table");
  const [dimension, setDimension] = useState<WidgetSpec["dimension"]>(initial?.dimension ?? "country");
  const [selectedMetrics, setSelectedMetrics] = useState<WidgetSpec["metric"][]>(
    initial?.metrics?.length ? initial.metrics : [initial?.metric ?? "unique_meetings", "fund_meetings", "dissent_rate"],
  );
  const [primaryMetric, setPrimaryMetric] = useState<WidgetSpec["metric"]>(initial?.metric ?? "unique_meetings");
  const [limit, setLimit] = useState<number>(initial?.limit ?? 12);
  const [sortDir, setSortDir] = useState<"desc" | "asc">(initial?.sort_dir ?? "desc");
  const [span, setSpan] = useState<1 | 2>(initial?.span ?? 1);

  const toggleMetric = (m: WidgetSpec["metric"]) => {
    setSelectedMetrics((prev) => {
      const exists = prev.includes(m);
      if (exists && prev.length === 1) return prev;
      const next = exists ? prev.filter((x) => x !== m) : [...prev, m];
      if (!next.includes(primaryMetric)) setPrimaryMetric(next[0]);
      return next;
    });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const cols = selectedMetrics.length ? selectedMetrics : [primaryMetric];
    const sortCol = cols.includes(primaryMetric) ? primaryMetric : cols[0];
    onSave({
      widget_id: initial?.widget_id ?? `w-${Date.now().toString(36)}`,
      title: title.trim() || "Untitled Chart",
      subtitle: subtitle.trim(),
      chart_type: chartType,
      dimension,
      metric: sortCol,
      metrics: cols,
      limit: Math.max(1, Math.min(50, limit)),
      sort_dir: sortDir,
      span,
    });
  };

  return (
    <div className="vs-modal-backdrop" role="dialog" aria-modal="true" aria-label="Chart Builder">
      <form className="vs-modal" onSubmit={handleSubmit}>
        <div className="vs-modal-head">
          <h3>{initial ? "Edit Widget & Columns" : "Add Custom Multi-Column Widget"}</h3>
          <button type="button" className="secondary" onClick={onClose}>Close</button>
        </div>
        <div className="vs-modal-grid">
          <label>
            Widget Title
            <input value={title} onChange={(e) => setTitle(e.target.value)} required />
          </label>
          <label>
            Subtitle / Analytical Note
            <input value={subtitle} onChange={(e) => setSubtitle(e.target.value)} placeholder="Optional caption" />
          </label>
          <div className="vs-modal-row">
            <label>
              Visual Type
              <select value={chartType} onChange={(e) => setChartType(e.target.value as NonNullable<WidgetSpec["chart_type"]>)}>
                {CHART_TYPES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>
            </label>
            <label>
              Group By (Dimension)
              <select value={dimension} onChange={(e) => setDimension(e.target.value as WidgetSpec["dimension"])}>
                {DIMENSIONS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
              </select>
            </label>
          </div>
          <fieldset className="vs-metric-picker">
            <legend>Columns / Series to Display (pick 1 or more)</legend>
            <div className="vs-metric-checks">
              {METRICS.map((m) => (
                <label key={m.value} className="vs-check-lbl">
                  <input
                    type="checkbox"
                    checked={selectedMetrics.includes(m.value)}
                    onChange={() => toggleMetric(m.value)}
                  />
                  {m.label}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="vs-modal-row">
            <label>
              Primary / Sort Column
              <select value={primaryMetric} onChange={(e) => setPrimaryMetric(e.target.value as WidgetSpec["metric"])}>
                {selectedMetrics.map((m) => {
                  const found = METRICS.find((x) => x.value === m);
                  return <option key={m} value={m}>{found?.label ?? m}</option>;
                })}
              </select>
            </label>
            <label>
              Sort Order
              <select value={sortDir} onChange={(e) => setSortDir(e.target.value as "desc" | "asc")}>
                <option value="desc">Highest first (Desc)</option>
                <option value="asc">Lowest first (Asc)</option>
              </select>
            </label>
          </div>
          <div className="vs-modal-row">
            <label>
              Top N Rows
              <input type="number" min={3} max={50} value={limit} onChange={(e) => setLimit(Number(e.target.value))} />
            </label>
            <label>
              Layout Width
              <select value={span} onChange={(e) => setSpan(Number(e.target.value) as 1 | 2)}>
                <option value={1}>Half Width (1 col)</option>
                <option value={2}>Full Width (2 cols)</option>
              </select>
            </label>
          </div>
        </div>
        <div className="vs-modal-foot">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="submit">{initial ? "Update Widget" : "Add to Dashboard"}</button>
        </div>
      </form>
    </div>
  );
}
