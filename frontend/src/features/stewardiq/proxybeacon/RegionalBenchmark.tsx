import type { RegionalBenchmarkOut } from "./analyticsApi";

const C_NAVY = "#0B1F3A";
const C_PETROL = "#2E9AA6";
const C_VIOLET = "#6D4C9E";
const C_BLUE = "#3B7DD8";
const C_GREEN = "#1E6B4B";
const C_RED = "#B8434A";

export const REGION_OPTIONS = [
  "Europe (ex-UK)",
  "United Kingdom",
  "North America",
  "Asia-Pacific (Dev.)",
  "Emerging Markets",
  "Germany",
  "USA",
  "Japan",
  "China",
  "France",
  "Switzerland",
];

export const SECTOR_OPTIONS = [
  "Financials",
  "Technology",
  "Industrials",
  "Healthcare",
  "Energy & Utilities",
  "Materials & Chemicals",
  "Consumer & Retail",
  "Real Estate & Telecom",
];

export function RegionalBenchmark({
  data,
  dateRange = "2023–2026",
  forceTable = false,
  onSelectTopic,
}: {
  data: RegionalBenchmarkOut;
  dateRange?: string;
  forceTable?: boolean;
  onSelectTopic?: (topic: string) => void;
}) {
  const yearly = data.yearly ?? [];
  const cats = data.by_category ?? [];
  const secs = data.by_sector ?? [];
  const topics = data.emerging_topics ?? [];

  if (forceTable) {
    return (
      <div className="vs-grid">
        <article className="vs-card">
          <header className="vs-card-head">
            <div className="vs-card-title">
              <h3>Differences &amp; Commonalities by Category<span className="vs-cnt">{dateRange}</span></h3>
              <p>{data.focus} vs. {data.benchmark}</p>
            </div>
          </header>
          <div className="vs-card-body">
            <table className="pb-rows vs-table">
              <thead>
                <tr>
                  <th>Category</th>
                  <th className="vs-num">{data.focus}</th>
                  <th className="vs-num">{data.benchmark}</th>
                  <th className="vs-num">Gap (pp)</th>
                </tr>
              </thead>
              <tbody>
                {cats.map((r) => (
                  <tr key={r.label}>
                    <td>{r.label}</td>
                    <td className="vs-num vs-mono">{(r.focus_dissent_pct ?? 0).toFixed(1)}%</td>
                    <td className="vs-num vs-mono">{(r.benchmark_dissent_pct ?? 0).toFixed(1)}%</td>
                    <td className="vs-num vs-mono" style={{ color: (r.gap_pp ?? 0) > 0 ? C_RED : C_GREEN }}>
                      {(r.gap_pp ?? 0) > 0 ? "+" : ""}{(r.gap_pp ?? 0).toFixed(1)} pp
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>

        <article className="vs-card">
          <header className="vs-card-head">
            <div className="vs-card-title">
              <h3>New &amp; Emerging Stewardship Topics<span className="vs-cnt">{dateRange}</span></h3>
              <p>Multi-year surge, DWS support &amp; regional hotspot · click a topic to inspect matching proposals</p>
            </div>
          </header>
          <div className="vs-card-body">
            <table className="pb-rows vs-table">
              <thead>
                <tr>
                  <th>Topic</th>
                  <th>Pillar</th>
                  <th className="vs-num">Items</th>
                  <th className="vs-num">FOR %</th>
                  <th>Top Region</th>
                </tr>
              </thead>
              <tbody>
                {topics.map((t) => (
                  <tr
                    key={t.topic}
                    onClick={() => onSelectTopic?.(t.topic)}
                    style={{ cursor: onSelectTopic ? "pointer" : undefined }}
                    title={onSelectTopic ? `Open Proposal Categories filtered to "${t.topic}"` : undefined}
                  >
                    <td><strong>{t.topic}</strong></td>
                    <td className="vs-mono">{t.pillar}</td>
                    <td className="vs-num vs-mono">{t.total}</td>
                    <td className="vs-num vs-mono">{(t.for_rate_pct ?? 0).toFixed(1)}%</td>
                    <td className="vs-muted">{t.top_region}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      </div>
    );
  }

  // Dual-line SVG for multi-year dissent evolution (Focus vs Benchmark)
  const w = 520;
  const h = 200;
  const padL = 38;
  const padR = 16;
  const padT = 22;
  const padB = 30;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxY = Math.max(
    ...yearly.flatMap((y) => [y.focus_dissent_pct ?? 0, y.benchmark_dissent_pct ?? 0]),
    40,
  );
  const xAt = (i: number) => (yearly.length <= 1 ? padL + plotW / 2 : padL + (i / (yearly.length - 1)) * plotW);
  const yAt = (v: number) => padT + plotH - (v / maxY) * plotH;
  const focusPts = yearly.map((y, i) => `${xAt(i).toFixed(1)},${yAt(y.focus_dissent_pct ?? 0).toFixed(1)}`).join(" ");
  const benchPts = yearly.map((y, i) => `${xAt(i).toFixed(1)},${yAt(y.benchmark_dissent_pct ?? 0).toFixed(1)}`).join(" ");

  return (
    <div className="vs-grid">
      {/* 1. Multi-Year Divergence & Convergence Trend */}
      <article className="vs-card">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>Multi-Year Dissent Evolution (2023–2026)</h3>
            <p>{data.focus} vs. {data.benchmark} · {data.sector}</p>
          </div>
        </header>
        <div className="vs-card-body">
          <div className="vs-legend" style={{ marginBottom: 6 }}>
            <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_NAVY }} />{data.focus}</span>
            <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_PETROL }} />{data.benchmark}</span>
          </div>
          <svg viewBox={`0 0 ${w} ${h}`} className="vs-svg" role="img" aria-label="Multi-year regional dissent comparison">
            <line x1={padL} y1={padT + plotH} x2={w - padR} y2={padT + plotH} stroke="var(--arp-line)" />
            <line x1={padL} y1={padT + plotH / 2} x2={w - padR} y2={padT + plotH / 2} stroke="var(--arp-line)" strokeDasharray="3 3" opacity={0.5} />
            {yearly.length > 1 && <polyline fill="none" stroke={C_NAVY} strokeWidth={2.5} points={focusPts} />}
            {yearly.length > 1 && <polyline fill="none" stroke={C_PETROL} strokeWidth={2.3} strokeDasharray="5 3" points={benchPts} />}
            {yearly.map((y, i) => (
              <g key={y.year}>
                <circle cx={xAt(i)} cy={yAt(y.focus_dissent_pct ?? 0)} r={4} fill={C_NAVY} />
                <text x={xAt(i)} y={yAt(y.focus_dissent_pct ?? 0) - 8} textAnchor="middle" fontSize={10.5} fill="var(--arp-ink)" className="vs-mono">
                  {(y.focus_dissent_pct ?? 0).toFixed(1)}%
                </text>
                <circle cx={xAt(i)} cy={yAt(y.benchmark_dissent_pct ?? 0)} r={3.5} fill={C_PETROL} />
                <text x={xAt(i)} y={h - 9} textAnchor="middle" fontSize={11} fill="var(--arp-ink3)" className="vs-mono">
                  {y.year}
                </text>
              </g>
            ))}
          </svg>
        </div>
      </article>

      {/* 2. Differences vs Commonalities (Category Dumbbell) */}
      <article className="vs-card">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>Differences &amp; Commonalities by Category<span className="vs-cnt">{dateRange} · {cats.length}</span></h3>
            <p>Sorted by largest dissent gap (pp) between {data.focus} and {data.benchmark}</p>
          </div>
        </header>
        <div className="vs-card-body">
          <div className="vs-hbars">
            <div className="vs-hbar-head">
              <span>Category</span>
              <span>{data.focus} vs. Peer (0–60%)</span>
              <span className="vs-num">Gap</span>
            </div>
            {cats.slice(0, 8).map((r) => {
              const fPct = Math.min(100, ((r.focus_dissent_pct ?? 0) / 60) * 100);
              const bPct = Math.min(100, ((r.benchmark_dissent_pct ?? 0) / 60) * 100);
              const left = Math.min(fPct, bPct);
              const width = Math.max(1.5, Math.abs(fPct - bPct));
              const gap = r.gap_pp ?? 0;
              return (
                <div key={r.label} className="vs-hbar-multi" style={{ gridTemplateColumns: "minmax(120px, 175px) minmax(0, 1fr) 68px" }}>
                  <span className="vs-hbar-lbl" title={r.label}>{r.label}</span>
                  <div style={{ position: "relative", height: 14, display: "flex", alignItems: "center" }}>
                    <div style={{ position: "absolute", left: 0, right: 0, height: 2, background: "var(--arp-line)" }} />
                    <div style={{ position: "absolute", left: `${left}%`, width: `${width}%`, height: 4, background: Math.abs(gap) <= 3 ? C_GREEN : C_VIOLET, borderRadius: 2 }} />
                    <span title={`${data.focus}: ${(r.focus_dissent_pct ?? 0).toFixed(1)}%`} style={{ position: "absolute", left: `calc(${fPct}% - 5px)`, width: 10, height: 10, borderRadius: "50%", background: C_NAVY }} />
                    <span title={`${data.benchmark}: ${(r.benchmark_dissent_pct ?? 0).toFixed(1)}%`} style={{ position: "absolute", left: `calc(${bPct}% - 4px)`, width: 8, height: 8, borderRadius: "50%", background: C_PETROL }} />
                  </div>
                  <span className="vs-hbar-val vs-mono" style={{ color: Math.abs(gap) <= 3 ? C_GREEN : gap > 0 ? C_RED : C_BLUE }}>
                    {gap > 0 ? "+" : ""}{gap.toFixed(1)}pp
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </article>

      {/* 3. Sector Specifics */}
      <article className="vs-card">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>Sector Specifics ({data.focus} vs. Peer)<span className="vs-cnt">{dateRange} · {secs.length}</span></h3>
            <p>Dissent rate (%) and gap across GICS sectors</p>
          </div>
        </header>
        <div className="vs-card-body">
          <div className="vs-hbars">
            {secs.slice(0, 8).map((s, idx) => (
              <div key={s.label} className="vs-hbar-multi" style={{ gridTemplateColumns: "minmax(120px, 165px) minmax(0, 1fr) 58px 64px" }}>
                <span className="vs-hbar-lbl" title={s.label}>{s.label}</span>
                <div className="vs-hbar-track">
                  <div className="vs-hbar-fill" style={{ width: `${Math.min(100, (s.focus_dissent_pct ?? 0) * 1.8).toFixed(1)}%`, background: [C_NAVY, C_PETROL, C_VIOLET, C_BLUE, C_GREEN][idx % 5] }} />
                </div>
                <span className="vs-hbar-val vs-mono">{(s.focus_dissent_pct ?? 0).toFixed(1)}%</span>
                <span className="vs-hbar-val vs-mono vs-muted">
                  {(s.gap_pp ?? 0) > 0 ? "+" : ""}{(s.gap_pp ?? 0).toFixed(1)}pp
                </span>
              </div>
            ))}
          </div>
        </div>
      </article>

      {/* 4. New & Emerging Topics */}
      <article className="vs-card">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>New &amp; Emerging Stewardship Topics<span className="vs-cnt">{dateRange} · {topics.length}</span></h3>
            <p>Rising governance &amp; E&amp;S themes, DWS FOR support &amp; hotspots · click a topic to drill into Proposal Categories</p>
          </div>
        </header>
        <div className="vs-card-body">
          <div className="vs-hbars">
            {topics.map((t, idx) => (
              <div
                key={t.topic}
                className="vs-hbar-multi"
                onClick={() => onSelectTopic?.(t.topic)}
                role={onSelectTopic ? "button" : undefined}
                tabIndex={onSelectTopic ? 0 : undefined}
                onKeyDown={(e) => {
                  if (onSelectTopic && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    onSelectTopic(t.topic);
                  }
                }}
                style={{
                  gridTemplateColumns: "minmax(145px, 1fr) 56px 64px 108px",
                  cursor: onSelectTopic ? "pointer" : undefined,
                }}
                title={onSelectTopic ? `Open Proposal Categories filtered to "${t.topic}"` : undefined}
              >
                <span className="vs-hbar-lbl" title={t.topic}>
                  <strong className="vs-mono" style={{ color: [C_NAVY, C_PETROL, C_VIOLET, C_BLUE, C_GREEN][idx % 5], marginRight: 6 }}>{t.pillar}</strong>
                  {t.topic}
                </span>
                <span className="vs-hbar-val vs-mono">{t.total}</span>
                <span className="vs-hbar-val vs-mono" style={{ color: C_GREEN }}>{(t.for_rate_pct ?? 0).toFixed(0)}% FOR</span>
                <span className="vs-hbar-val vs-muted" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{t.top_region}</span>
              </div>
            ))}
            {topics.length === 0 && <p className="vs-empty">No emerging topic keywords matched the current filter.</p>}
          </div>
        </div>
      </article>
    </div>
  );
}
