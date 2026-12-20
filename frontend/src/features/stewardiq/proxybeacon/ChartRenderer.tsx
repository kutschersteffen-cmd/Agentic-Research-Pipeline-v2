import type { WidgetColumnOut, WidgetPointOut, WidgetSpec } from "./analyticsApi";

const PALETTE = [
  "#0B1F3A", // Dark Navy
  "#2E9AA6", // Petrol (light)
  "#6D4C9E", // Violet
  "#3B7DD8", // Mid Blue
  "#1E6B4B", // Dark Green
  "#C98A2E", // Warm Amber
  "#B8434A", // Muted Crimson
  "#5E748C", // Slate Blue-Grey
  "#4FB3A5", // Soft Mint Teal
  "#9B5A82", // Plum Rose
];

function fmtVal(val: number, key: string): string {
  if (key === "dissent_rate" || key === "share_pct" || key === "for_rate") return `${val.toFixed(1)}%`;
  if (val >= 10000 && key === "fund_meetings") return `${(val / 1000).toFixed(1)}k`;
  return val.toLocaleString("en-US");
}

function getMetricVal(p: WidgetPointOut, key: string): number {
  const map = p.values ?? {};
  if (key in map) return Number(map[key]);
  if (key === "share_pct") return Number(p.share_pct);
  return Number(p.value);
}

function GroupedBarChart({ points, columns }: { points: WidgetPointOut[]; columns: WidgetColumnOut[] }) {
  const series = columns.filter((c) => c.key !== "share_pct").slice(0, 3);
  const activeCols = series.length ? series : columns.slice(0, 1);
  const maxByCol = activeCols.map((c) => Math.max(...points.map((p) => getMetricVal(p, c.key)), 1));
  const w = 520;
  const h = 210;
  const padL = 34;
  const padR = 14;
  const padT = 24;
  const padB = 34;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const slot = plotW / Math.max(points.length, 1);
  const bw = Math.min(34, Math.max(8, (slot * 0.72) / activeCols.length));

  return (
    <div className="vs-chart-block">
      {activeCols.length > 1 && (
        <div className="vs-legend">
          {activeCols.map((c, ci) => (
            <span key={c.key} className="vs-legend-item">
              <span className="vs-swatch" style={{ background: PALETTE[ci % PALETTE.length] }} />
              {c.label}
            </span>
          ))}
        </div>
      )}
      <svg viewBox={`0 0 ${w} ${h}`} className="vs-svg" role="img" aria-label="Grouped bar chart">
        <line x1={padL} y1={padT + plotH} x2={w - padR} y2={padT + plotH} stroke="var(--arp-line)" />
        <line x1={padL} y1={padT + plotH / 2} x2={w - padR} y2={padT + plotH / 2} stroke="var(--arp-line)" strokeDasharray="3 3" opacity={0.5} />
        {points.map((p, i) => {
          const cx = padL + i * slot + slot / 2;
          const groupW = activeCols.length * bw + (activeCols.length - 1) * 3;
          const startX = cx - groupW / 2;
          return (
            <g key={p.label}>
              {activeCols.map((c, ci) => {
                const v = getMetricVal(p, c.key);
                const bh = (v / maxByCol[ci]) * plotH;
                const y = padT + plotH - bh;
                const x = startX + ci * (bw + 3);
                const fill = activeCols.length === 1 ? PALETTE[i % PALETTE.length] : PALETTE[ci % PALETTE.length];
                return (
                  <g key={c.key}>
                    <rect x={x} y={y} width={bw} height={bh} rx={3} fill={fill} opacity={0.92}>
                      <title>{`${p.label} · ${c.label}: ${fmtVal(v, c.key)}`}</title>
                    </rect>
                    <text x={x + bw / 2} y={y - 5} textAnchor="middle" fontSize={11} fill="var(--arp-ink)" className="vs-mono">
                      {fmtVal(v, c.key)}
                    </text>
                  </g>
                );
              })}
              <text x={cx} y={h - 10} textAnchor="middle" fontSize={11} fill="var(--arp-ink3)">
                {p.label.slice(0, 12)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function MultiLineChart({ points, columns }: { points: WidgetPointOut[]; columns: WidgetColumnOut[] }) {
  const series = columns.filter((c) => c.key !== "share_pct").slice(0, 3);
  const activeCols = series.length ? series : columns.slice(0, 1);
  const maxByCol = activeCols.map((c) => Math.max(...points.map((p) => getMetricVal(p, c.key)), 1));
  const w = 520;
  const h = 210;
  const padL = 42;
  const padR = 16;
  const padT = 20;
  const padB = 34;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const denom = Math.max(points.length - 1, 1);
  const xAt = (i: number) => padL + (i / denom) * plotW;

  return (
    <div className="vs-chart-block">
      {activeCols.length > 1 && (
        <div className="vs-legend">
          {activeCols.map((c, ci) => (
            <span key={c.key} className="vs-legend-item">
              <span className="vs-swatch" style={{ background: PALETTE[(ci + 1) % PALETTE.length] }} />
              {c.label}
            </span>
          ))}
        </div>
      )}
      <svg viewBox={`0 0 ${w} ${h}`} className="vs-svg" role="img" aria-label="Line chart">
        <line x1={padL} y1={padT + plotH} x2={w - padR} y2={padT + plotH} stroke="var(--arp-line)" />
        <line x1={padL} y1={padT + plotH / 2} x2={w - padR} y2={padT + plotH / 2} stroke="var(--arp-line)" strokeDasharray="3 3" opacity={0.5} />
        {activeCols.map((c, ci) => {
          const strokeCol = PALETTE[(ci + 1) % PALETTE.length];
          const dotCol = ci === 0 ? PALETTE[0] : strokeCol;
          const yAt = (v: number) => padT + plotH - (v / maxByCol[ci]) * plotH;
          const poly = points.map((p, i) => `${xAt(i).toFixed(1)},${yAt(getMetricVal(p, c.key)).toFixed(1)}`).join(" ");
          return (
            <g key={c.key}>
              <polyline fill="none" stroke={strokeCol} strokeWidth={2.5} points={poly} />
              {points.map((p, i) => {
                const v = getMetricVal(p, c.key);
                const y = yAt(v);
                return (
                  <g key={p.label}>
                    <circle cx={xAt(i)} cy={y} r={3.8} fill={dotCol}>
                      <title>{`${p.label} · ${c.label}: ${fmtVal(v, c.key)}`}</title>
                    </circle>
                    {activeCols.length === 1 && points.length <= 12 && (
                      <text x={xAt(i)} y={y - 8} textAnchor="middle" fontSize={10.5} fill="var(--arp-ink)" className="vs-mono">
                        {fmtVal(v, c.key)}
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          );
        })}
        {points.map((p, i) => (
          <text key={p.label} x={xAt(i)} y={h - 10} textAnchor="middle" fontSize={11} fill="var(--arp-ink3)">
            {p.label.slice(0, 6)}
          </text>
        ))}
      </svg>
    </div>
  );
}

function DonutChart({ points, columns }: { points: WidgetPointOut[]; columns: WidgetColumnOut[] }) {
  const primary = columns[0];
  const total = points.reduce((acc, p) => acc + Math.max(0, getMetricVal(p, primary.key)), 0) || 1;
  const r = 54;
  const cx = 74;
  const cy = 74;
  const circ = 2 * Math.PI * r;
  const segments = points.reduce<{ p: WidgetPointOut; v: number; len: number; offset: number; color: string }[]>(
    (acc, p, i) => {
      const v = Math.max(0, getMetricVal(p, primary.key));
      const len = (v / total) * circ;
      const offset = acc.length ? acc[acc.length - 1].offset + acc[acc.length - 1].len : 0;
      acc.push({ p, v, len, offset, color: PALETTE[i % PALETTE.length] });
      return acc;
    },
    [],
  );

  return (
    <div className="vs-donut-wrap">
      <svg viewBox="0 0 148 148" className="vs-donut-svg" role="img" aria-label="Donut chart">
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="var(--arp-line)" strokeWidth={20} opacity={0.3} />
        {segments.map((s) => (
          <circle
            key={s.p.label}
            cx={cx}
            cy={cy}
            r={r}
            fill="none"
            stroke={s.color}
            strokeWidth={20}
            strokeDasharray={`${Math.max(s.len, 0.5).toFixed(2)} ${circ.toFixed(2)}`}
            strokeDashoffset={(-s.offset).toFixed(2)}
            transform={`rotate(-90 ${cx} ${cy})`}
          >
            <title>{`${s.p.label}: ${fmtVal(s.v, primary.key)} (${((s.v / total) * 100).toFixed(1)}%)`}</title>
          </circle>
        ))}
        <text x={cx} y={cy - 2} textAnchor="middle" fontSize={14} fontWeight={600} fill="var(--arp-ink)" className="vs-mono">
          {fmtVal(total, primary.key)}
        </text>
        <text x={cx} y={cy + 13} textAnchor="middle" fontSize={9.5} fill="var(--arp-ink3)">
          {primary.label.slice(0, 14)}
        </text>
      </svg>
      <div className="vs-stacked-legend">
        {segments.map((s) => (
          <div className="vs-stacked-item" key={s.p.label}>
            <span className="vs-swatch" style={{ background: s.color }} />
            <span className="vs-stacked-name" title={s.p.label}>{s.p.label}</span>
            <span className="vs-mono vs-muted">
              {fmtVal(s.v, primary.key)} ({((s.v / total) * 100).toFixed(1)}%)
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function MultiColumnHBar({ points, columns }: { points: WidgetPointOut[]; columns: WidgetColumnOut[] }) {
  const primary = columns[0];
  const extras = columns.slice(1);
  const maxVal = Math.max(...points.map((p) => getMetricVal(p, primary.key)), 1);
  return (
    <div className="vs-hbars">
      <div className="vs-hbar-head">
        <span>Category</span>
        <span>{primary.label}</span>
        {extras.map((c) => (
          <span key={c.key} className="vs-num">{c.label}</span>
        ))}
      </div>
      {points.map((p, i) => {
        const pv = getMetricVal(p, primary.key);
        const pct = (pv / maxVal) * 100;
        const color = PALETTE[i % PALETTE.length];
        return (
          <div className="vs-hbar-multi" key={p.label} style={{ gridTemplateColumns: `minmax(110px, 160px) minmax(0, 1fr) 74px ${extras.map(() => "74px").join(" ")}` }}>
            <span className="vs-hbar-lbl" title={p.label}>{p.label}</span>
            <div className="vs-hbar-track">
              <div className="vs-hbar-fill" style={{ width: `${pct.toFixed(1)}%`, background: color }} />
            </div>
            <span className="vs-hbar-val vs-mono">{fmtVal(pv, primary.key)}</span>
            {extras.map((c) => (
              <span key={c.key} className="vs-hbar-val vs-mono vs-muted">
                {fmtVal(getMetricVal(p, c.key), c.key)}
              </span>
            ))}
          </div>
        );
      })}
    </div>
  );
}

function StackedChart({ points, columns }: { points: WidgetPointOut[]; columns: WidgetColumnOut[] }) {
  const primary = columns[0];
  const total = points.reduce((acc, p) => acc + getMetricVal(p, primary.key), 0) || 1;
  return (
    <div className="vs-stacked-wrap">
      <div className="vs-stacked-bar">
        {points.map((p, i) => {
          const v = getMetricVal(p, primary.key);
          const pct = (v / total) * 100;
          return (
            <div
              key={p.label}
              style={{ width: `${Math.max(pct, 0.8).toFixed(2)}%`, background: PALETTE[i % PALETTE.length] }}
              title={`${p.label}: ${fmtVal(v, primary.key)} (${pct.toFixed(1)}%)`}
            />
          );
        })}
      </div>
      <div className="vs-stacked-legend">
        {points.map((p, i) => {
          const v = getMetricVal(p, primary.key);
          return (
            <div className="vs-stacked-item" key={p.label}>
              <span className="vs-swatch" style={{ background: PALETTE[i % PALETTE.length] }} />
              <span className="vs-stacked-name">{p.label}</span>
              <span className="vs-mono vs-muted">
                {fmtVal(v, primary.key)} ({p.share_pct.toFixed(1)}%)
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function MultiColumnTable({ points, spec, columns }: { points: WidgetPointOut[]; spec: WidgetSpec; columns: WidgetColumnOut[] }) {
  return (
    <table className="pb-rows vs-table">
      <thead>
        <tr>
          <th>{spec.dimension.replace(/_/g, " ")}</th>
          {columns.map((c) => (
            <th key={c.key} className="vs-num">{c.label}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {points.map((p) => (
          <tr key={p.label}>
            <td>{p.label}</td>
            {columns.map((c) => (
              <td key={c.key} className="vs-num vs-mono">
                {fmtVal(getMetricVal(p, c.key), c.key)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ChartRenderer({
  spec,
  points,
  columns,
  forceTable = false,
}: {
  spec: WidgetSpec;
  points: WidgetPointOut[];
  columns?: WidgetColumnOut[];
  forceTable?: boolean;
}) {
  if (!points.length) {
    return <p className="vs-empty">No records match the active filter combination.</p>;
  }
  const cols: WidgetColumnOut[] = columns?.length
    ? columns
    : [{ key: spec.metric, label: spec.metric.replace(/_/g, " ") }];

  if (forceTable) {
    return <MultiColumnTable points={points} spec={spec} columns={cols} />;
  }

  switch (spec.chart_type) {
    case "line":
      return <MultiLineChart points={points} columns={cols} />;
    case "donut":
      return <DonutChart points={points} columns={cols} />;
    case "hbar":
      return <MultiColumnHBar points={points} columns={cols} />;
    case "stacked":
      return <StackedChart points={points} columns={cols} />;
    case "table":
      return <MultiColumnTable points={points} spec={spec} columns={cols} />;
    case "bar":
    default:
      return <GroupedBarChart points={points} columns={cols} />;
  }
}
