import type { ReactNode } from "react";
import type { StatsRow } from "./votingStats";

/** Charts for the voting analytics views: hand-drawn SVG over the rows of `/votes/stats`, no chart library. */

export const MEASURES = [
  { id: "items", label: "Items" },
  { id: "voted", label: "Voted" },
  { id: "against_management", label: "Against management" },
  { id: "against_pct", label: "Against %" },
  { id: "meetings", label: "Meetings" },
] as const;
export type Measure = (typeof MEASURES)[number]["id"];

/** `split`: the chart can show a second grouping (series, columns, panels); `needsSplit`: it cannot without one;
 * `additive`: parts of a whole, so only measures that add up (a percentage or a meeting count does not); `noMeasure`: it shows fixed measures. */
export const CHARTS = [
  { id: "bar", label: "Bars", split: true },
  { id: "line", label: "Lines", split: true },
  { id: "ranking", label: "Ranking bars" },
  { id: "lollipop", label: "Lollipop ranking" },
  { id: "stacked", label: "Stacked share", split: true, additive: true },
  { id: "donut", label: "Donut", additive: true },
  { id: "treemap", label: "Treemap", noMeasure: true },
  { id: "waffle", label: "Waffle", additive: true },
  { id: "diverging", label: "For vs against", noMeasure: true },
  { id: "scatter", label: "Scatter", noMeasure: true },
  { id: "heatmap", label: "Heat map", split: true, needsSplit: true },
  { id: "small", label: "Small multiples", split: true, needsSplit: true },
] as const;
export type ChartType = (typeof CHARTS)[number]["id"];

const PALETTE = ["#4F7CAC", "#2E9AA6", "#8B6BBF", "#3B7DD8", "#2E8B62", "#7C8F3E", "#C0525A", "#7F93AA", "#5A5FC0", "#B06A94"]; // readable on the light and the dark theme
const FOR = "#2E8B62";
const AGAINST = "#C0525A";
const PETROL = "46,154,166";
const label = (m: Measure) => MEASURES.find((x) => x.id === m)!.label;
const fmt = (m: Measure, v: number) => (m === "against_pct" ? `${v}%` : v.toLocaleString("en-US"));
const short = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const maxOf = (values: number[]) => Math.max(...values, 1);

/** The measures that add up across groups; a share of a percentage or of overlapping meeting counts means nothing. */
export const ADDITIVE: Measure[] = ["items", "voted", "against_management"];
const isAdditiveChart = (type: ChartType) => CHARTS.some((c) => c.id === type && "additive" in c);
/** How many groups a chart draws without a second grouping; heat maps draw them all. */
export const capOf = (type: ChartType): number | undefined => ({ bar: 12, line: 12 } as Partial<Record<ChartType, number>>)[type];

type Data = { rows: StatsRow[]; measure: Measure };
type Part = { name: string; v: number };

/** The `n` largest groups by the measure and one `Other` part with the rest, so the parts add up to the whole. */
function partsWithOther(rows: StatsRow[], measure: Measure, n: number): Part[] {
  const sorted = [...rows].sort((a, b) => b[measure] - a[measure]);
  const parts = sorted.slice(0, n).map((r) => ({ name: r.key, v: Math.max(r[measure], 0) }));
  const rest = sorted.slice(n).reduce((a, r) => a + Math.max(r[measure], 0), 0);
  return rest > 0 ? [...parts, { name: "Other", v: rest }] : parts;
}
const W = 560;
const H = 240;
const PAD = { l: 44, r: 14, t: 24, b: 34 };

/** x values and series of the rows: one series (named after the measure) without a second grouping. */
function grid({ rows, measure }: Data) {
  const xs = [...new Set(rows.map((r) => r.key))];
  const series = [...new Set(rows.map((r) => r.key2 ?? label(measure)))];
  const cells = new Map(rows.map((r) => [`${r.key}\u0000${r.key2 ?? label(measure)}`, r[measure]]));
  return { xs, series, at: (x: string, s: string) => cells.get(`${x}\u0000${s}`) ?? 0 };
}

function Legend({ names }: { names: string[] }) {
  if (names.length < 2) return null;
  return (
    <div className="pb-ch-legend">
      {names.map((n, i) => <span key={n}><i style={{ background: PALETTE[i % PALETTE.length] }} />{n}</span>)}
    </div>
  );
}

/** A drawing wider than `W` scrolls sideways; one narrower than `W` (few columns) fits a phone, and stays small on a wide screen. */
function Svg({ name, height = H, width = W, children }: { name: string; height?: number; width?: number; children: ReactNode }) {
  const style = width > W ? { minWidth: width } : width < W ? { minWidth: width, maxWidth: width * 1.6 } : undefined;
  return <svg viewBox={`0 0 ${width} ${height}`} className="pb-ch-svg" style={style} role="img" aria-label={name}>{children}</svg>;
}

/** The width of an x-axis chart: a few slots (the usual four years) need less than `W`, so a phone shows all of them. */
const widthFor = (slots: number) => (slots <= 6 ? Math.max(300, PAD.l + PAD.r + slots * 62) : W);

const SLANT_BELOW = 56; // slots narrower than this get slanted labels
/** The height of a chart with an x axis: slanted labels hang below the plot and need room. */
const heightFor = (slot: number) => (slot < SLANT_BELOW ? H + 34 : H);

/** An x label under the plot; slanted when the slots are narrow. */
function XLabel({ x, text, slot }: { x: number; text: string; slot: number }) {
  const slanted = slot < SLANT_BELOW;
  const y = H - PAD.b + (slanted ? 12 : 16);
  return (
    <text x={x} y={y} textAnchor={slanted ? "end" : "middle"} fontSize={11} fill="var(--arp-ink3)" transform={slanted ? `rotate(-35 ${x} ${y})` : undefined}>
      {short(text, 10)}
      {text.length > 10 && <title>{text}</title>}
    </text>
  );
}

function Axes({ max, m, width = W }: { max: number; m: Measure; width?: number }) {
  const y = (f: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - f);
  return (
    <>
      {[0, 0.5, 1].map((f) => (
        <g key={f}>
          <line x1={PAD.l} x2={width - PAD.r} y1={y(f)} y2={y(f)} stroke="var(--arp-line)" strokeDasharray={f ? "3 3" : undefined} />
          <text x={PAD.l - 6} y={y(f) + 3} textAnchor="end" fontSize={10} fill="var(--arp-ink3)">{fmt(m, Math.round(max * f * 100) / 100)}</text>
        </g>
      ))}
    </>
  );
}

function Bars({ d }: { d: Data }) {
  const { xs, series, at } = grid(d);
  const shown = series;
  const max = maxOf(xs.flatMap((x) => series.map((s) => at(x, s))));
  const width = widthFor(xs.length);
  const slot = (width - PAD.l - PAD.r) / Math.max(xs.length, 1);
  const bw = Math.min(34, (slot * 0.72) / shown.length);
  const base = H - PAD.b;
  return (
    <>
      <Svg name={`Bar chart of ${label(d.measure)}`} width={width} height={heightFor(slot)}>
        <Axes max={max} m={d.measure} width={width} />
        {xs.map((x, i) => (
          <g key={x}>
            {shown.map((s, j) => {
              const v = at(x, s);
              const h = (v / max) * (base - PAD.t);
              const px = PAD.l + i * slot + slot / 2 - (shown.length * bw) / 2 + j * bw;
              return (
                <rect key={s} x={px} y={base - h} width={bw - 2} height={h} rx={2} fill={PALETTE[(shown.length === 1 ? i : j) % PALETTE.length]}>
                  <title>{`${x} · ${s}: ${fmt(d.measure, v)}`}</title>
                </rect>
              );
            })}
            <XLabel x={PAD.l + i * slot + slot / 2} text={x} slot={slot} />
          </g>
        ))}
      </Svg>
      <Legend names={series} />
    </>
  );
}

function Lines({ d }: { d: Data }) {
  const { xs, series, at } = grid(d);
  const max = maxOf(xs.flatMap((x) => series.map((s) => at(x, s))));
  const width = widthFor(xs.length);
  const slot = (width - PAD.l - PAD.r) / Math.max(xs.length, 1);
  const xAt = (i: number) => PAD.l + (i + 0.5) * slot; // half a slot in from the axis, like the bars, so the first label stays inside
  const yAt = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / max);
  return (
    <>
      <Svg name={`Line chart of ${label(d.measure)}`} width={width} height={heightFor(slot)}>
        <Axes max={max} m={d.measure} width={width} />
        {series.map((s, j) => {
          const color = PALETTE[(j + 1) % PALETTE.length];
          return (
            <g key={s}>
              <polyline fill="none" stroke={color} strokeWidth={2.5} points={xs.map((x, i) => `${xAt(i)},${yAt(at(x, s))}`).join(" ")} />
              {xs.map((x, i) => (
                <circle key={x} cx={xAt(i)} cy={yAt(at(x, s))} r={3.6} fill={color}><title>{`${x} · ${s}: ${fmt(d.measure, at(x, s))}`}</title></circle>
              ))}
            </g>
          );
        })}
        {xs.map((x, i) => <XLabel key={x} x={xAt(i)} text={x} slot={slot} />)}
      </Svg>
      <Legend names={series} />
    </>
  );
}

function Ranking({ d, dots }: { d: Data; dots?: boolean }) {
  const rows = [...d.rows].sort((a, b) => b[d.measure] - a[d.measure]).slice(0, 15);
  const max = maxOf(rows.map((r) => r[d.measure]));
  const L = 190;
  const rowH = 24;
  const x = (v: number) => L + (v / max) * (W - L - 70);
  return (
    <Svg name={`${dots ? "Lollipop" : "Ranking"} chart of ${label(d.measure)}`} height={rows.length * rowH + 8}>
      {rows.map((r, i) => {
        const y = i * rowH + 14;
        return (
          <g key={r.key}>
            <text x={0} y={y + 3} fontSize={11.5} fill="var(--arp-ink)">{short(r.key, 24)}</text>
            {dots ? (
              <>
                <line x1={L} x2={x(r[d.measure])} y1={y} y2={y} stroke={PALETTE[1]} strokeWidth={2} />
                <circle cx={x(r[d.measure])} cy={y} r={5} fill={PALETTE[1]}><title>{`${r.key}: ${fmt(d.measure, r[d.measure])}`}</title></circle>
              </>
            ) : (
              <rect x={L} y={y - 5} width={Math.max(2, x(r[d.measure]) - L)} height={10} rx={2} fill={PALETTE[i % PALETTE.length]}><title>{`${r.key}: ${fmt(d.measure, r[d.measure])}`}</title></rect>
            )}
            <text x={x(r[d.measure]) + 9} y={y + 3} fontSize={11} fill="var(--arp-ink2)" className="pb-ch-mono">{fmt(d.measure, r[d.measure])}</text>
          </g>
        );
      })}
    </Svg>
  );
}

function Stacked({ d }: { d: Data }) {
  const { xs, series, at } = grid(d);
  const split = d.rows.some((r) => r.key2);
  const parts = split ? [] : partsWithOther(d.rows, d.measure, 9);
  const bars = split ? xs.map((x) => ({ name: x, parts: series.map((s) => ({ name: s, v: at(x, s) })) })) : [{ name: "", parts }];
  const L = split ? 90 : 0;
  return (
    <>
      <Svg name={`Stacked share of ${label(d.measure)}`} height={bars.length * 30 + 8}>
        {bars.map((b, i) => {
          const total = b.parts.reduce((a, p) => a + p.v, 0) || 1;
          let at0 = L;
          return (
            <g key={b.name || "all"}>
              <text x={0} y={i * 30 + 19} fontSize={11.5} fill="var(--arp-ink)">{short(b.name, 14)}</text>
              {b.parts.map((p, j) => {
                const w = (p.v / total) * (W - L);
                const x = at0;
                at0 += w;
                return <rect key={p.name} x={x} y={i * 30 + 6} width={Math.max(w, 0)} height={18} fill={PALETTE[j % PALETTE.length]}><title>{`${b.name ? `${b.name} · ` : ""}${p.name}: ${fmt(d.measure, p.v)} (${((p.v / total) * 100).toFixed(1)}%)`}</title></rect>;
              })}
            </g>
          );
        })}
      </Svg>
      <Legend names={split ? series : parts.map((p) => p.name)} />
    </>
  );
}

function Donut({ d }: { d: Data }) {
  const parts = partsWithOther(d.rows, d.measure, 7);
  const total = parts.reduce((a, p) => a + p.v, 0) || 1;
  const c = 2 * Math.PI * 54;
  let offset = 0;
  return (
    <div className="pb-ch-donut">
      <svg viewBox="0 0 148 148" className="pb-ch-donut-svg" role="img" aria-label={`Donut chart of ${label(d.measure)}`}>
        <circle cx={74} cy={74} r={54} fill="none" stroke="var(--arp-line)" strokeWidth={20} opacity={0.3} />
        {parts.map((p, i) => {
          const len = (p.v / total) * c;
          const o = offset;
          offset += len;
          return <circle key={p.name} cx={74} cy={74} r={54} fill="none" stroke={PALETTE[i % PALETTE.length]} strokeWidth={20} strokeDasharray={`${Math.max(len, 0.5)} ${c}`} strokeDashoffset={-o} transform="rotate(-90 74 74)"><title>{`${p.name}: ${fmt(d.measure, p.v)}`}</title></circle>;
        })}
        <text x={74} y={72} textAnchor="middle" fontSize={14} fontWeight={600} fill="var(--arp-ink)" className="pb-ch-mono">{fmt(d.measure, total)}</text>
        <text x={74} y={87} textAnchor="middle" fontSize={9.5} fill="var(--arp-ink3)">{label(d.measure)}</text>
      </svg>
      <ul className="pb-ch-key">
        {parts.map((p, i) => <li key={p.name}><i style={{ background: PALETTE[i % PALETTE.length] }} /><span>{p.name}</span><b className="pb-ch-mono">{fmt(d.measure, p.v)} ({((p.v / total) * 100).toFixed(1)}%)</b></li>)}
      </ul>
    </div>
  );
}

type Box = { row: StatsRow; x: number; y: number; w: number; h: number };
/** Splits the rows (largest first) into two halves of about equal weight, along the longer side, until one row is left. */
function layout(rows: StatsRow[], x: number, y: number, w: number, h: number): Box[] {
  if (rows.length === 1) return [{ row: rows[0], x, y, w, h }];
  const total = rows.reduce((a, r) => a + r.items, 0);
  let k = 1;
  let head = rows[0].items;
  while (k < rows.length - 1 && head + rows[k].items <= total / 2) head += rows[k++].items;
  const f = head / total;
  return w >= h
    ? [...layout(rows.slice(0, k), x, y, w * f, h), ...layout(rows.slice(k), x + w * f, y, w * (1 - f), h)]
    : [...layout(rows.slice(0, k), x, y, w, h * f), ...layout(rows.slice(k), x, y + h * f, w, h * (1 - f))];
}

function Treemap({ d }: { d: Data }) {
  const rows = [...d.rows].filter((r) => r.items > 0).sort((a, b) => b.items - a.items).slice(0, 24);
  if (!rows.length) return null;
  const top = maxOf(rows.map((r) => r.against_pct));
  return (
    <>
    <Svg name="Treemap: size is items, colour is against %">
      {layout(rows, 0, 0, W, H).map(({ row, x, y, w, h }) => (
        <g key={row.key}>
          <rect x={x + 1} y={y + 1} width={Math.max(w - 2, 0)} height={Math.max(h - 2, 0)} rx={3} fill={`rgba(${PETROL},${0.18 + 0.72 * (row.against_pct / top)})`} stroke="var(--arp-line)">
            <title>{`${row.key}: ${row.items.toLocaleString("en-US")} items, ${row.against_pct}% against`}</title>
          </rect>
          {w > 70 && h > 34 && (
            <>
              <text x={x + 8} y={y + 18} fontSize={11.5} fill="var(--arp-ink)">{short(row.key, Math.floor(w / 7))}</text>
              <text x={x + 8} y={y + 33} fontSize={10.5} fill="var(--arp-ink2)" className="pb-ch-mono">{row.against_pct}%</text>
            </>
          )}
        </g>
      ))}
    </Svg>
    <p className="muted">Size is items; the stronger the colour, the higher the against %.</p>
    </>
  );
}

function Waffle({ d }: { d: Data }) {
  const parts = partsWithOther(d.rows, d.measure, 5);
  const total = parts.reduce((a, p) => a + p.v, 0) || 1;
  const counts = parts.map((p) => Math.floor((p.v / total) * 100));
  let spare = 100 - counts.reduce((a, c) => a + c, 0);
  [...parts.keys()].sort((a, b) => ((parts[b].v / total) * 100) % 1 - ((parts[a].v / total) * 100) % 1).forEach((i) => { if (spare-- > 0) counts[i] += 1; });
  const cells = counts.flatMap((c, i) => Array.from({ length: c }, () => i));
  return (
    <div className="pb-ch-donut">
      <svg viewBox="0 0 150 150" className="pb-ch-donut-svg" role="img" aria-label={`Waffle chart of ${label(d.measure)}`}>
        {cells.map((p, i) => (
          <rect key={i} x={(i % 10) * 15} y={Math.floor(i / 10) * 15} width={13} height={13} rx={2} fill={PALETTE[p % PALETTE.length]}><title>{`${parts[p].name}: ${fmt(d.measure, parts[p].v)}`}</title></rect>
        ))}
      </svg>
      <ul className="pb-ch-key">
        {parts.map((p, i) => <li key={p.name}><i style={{ background: PALETTE[i % PALETTE.length] }} /><span>{p.name}</span><b className="pb-ch-mono">{counts[i]}%</b></li>)}
      </ul>
    </div>
  );
}

function Diverging({ d }: { d: Data }) {
  const rows = d.rows.slice(0, 15);
  const max = maxOf(rows.flatMap((r) => [r.against_management, r.voted - r.against_management]));
  const L = 170;
  const mid = L + (W - L) / 2;
  const half = (W - L) / 2 - 56;
  return (
    <>
      <Svg name="Diverging bars: votes against management left, with management right" height={rows.length * 24 + 8}>
        <line x1={mid} x2={mid} y1={0} y2={rows.length * 24} stroke="var(--arp-line)" />
        {rows.map((r, i) => {
          const a = (r.against_management / max) * half;
          const f = ((r.voted - r.against_management) / max) * half;
          const y = i * 24 + 14;
          return (
            <g key={r.key}>
              <text x={0} y={y + 3} fontSize={11.5} fill="var(--arp-ink)">{short(r.key, 26)}</text>
              <rect x={mid - a} y={y - 5} width={a} height={10} rx={2} fill={AGAINST}><title>{`${r.key}: ${r.against_management.toLocaleString("en-US")} against management`}</title></rect>
              <rect x={mid} y={y - 5} width={f} height={10} rx={2} fill={FOR}><title>{`${r.key}: ${(r.voted - r.against_management).toLocaleString("en-US")} with management`}</title></rect>
              <text x={mid - a - 5} y={y + 3} textAnchor="end" fontSize={10.5} fill="var(--arp-ink2)" className="pb-ch-mono">{r.against_management.toLocaleString("en-US")}</text>
              <text x={mid + f + 5} y={y + 3} fontSize={10.5} fill="var(--arp-ink2)" className="pb-ch-mono">{(r.voted - r.against_management).toLocaleString("en-US")}</text>
            </g>
          );
        })}
      </Svg>
      <div className="pb-ch-legend"><span><i style={{ background: AGAINST }} />Against management</span><span><i style={{ background: FOR }} />With management</span></div>
    </>
  );
}

function Scatter({ d }: { d: Data }) {
  const rows = d.rows.filter((r) => r.items > 0);
  const maxX = maxOf(rows.map((r) => r.items));
  const maxY = maxOf(rows.map((r) => r.against_pct));
  const x = (v: number) => PAD.l + (v / maxX) * (W - PAD.l - PAD.r - 30);
  const y = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / maxY);
  const named = new Set([...rows].sort((a, b) => b.items - a.items).slice(0, 3).concat([...rows].sort((a, b) => b.against_pct - a.against_pct).slice(0, 1)).map((r) => r.key));
  return (
    <Svg name="Scatter: items on the horizontal axis, against % on the vertical axis">
      <Axes max={maxY} m="against_pct" />
      <text x={W - PAD.r} y={H - 12} textAnchor="end" fontSize={10.5} fill="var(--arp-ink3)">Items (up to {maxX.toLocaleString("en-US")})</text>
      {rows.map((r) => (
        <g key={r.key}>
          <circle cx={x(r.items)} cy={y(r.against_pct)} r={5} fill={`rgba(${PETROL},0.75)`} stroke="var(--arp-ink)" strokeWidth={0.6}><title>{`${r.key}: ${r.items.toLocaleString("en-US")} items, ${r.against_pct}% against`}</title></circle>
          {named.has(r.key) && (
            <text x={x(r.items) + (x(r.items) > W * 0.6 ? -8 : 8)} y={y(r.against_pct) + 3} textAnchor={x(r.items) > W * 0.6 ? "end" : "start"} fontSize={10.5} fill="var(--arp-ink2)">{short(r.key, 18)}</text>
          )}
        </g>
      ))}
    </Svg>
  );
}

const HEAT = { label: 120, cell: 56, head: 50, slantedHead: 74, row: 26 };

/** Groups as rows and the second grouping as columns; the longer of the two runs down so the headers never overprint. */
function Heatmap({ d }: { d: Data }) {
  const g = grid(d);
  const flip = g.series.length > g.xs.length;
  const rowKeys = flip ? g.series : g.xs;
  const colKeys = flip ? g.xs : g.series;
  const value = (r: string, c: string) => (flip ? g.at(c, r) : g.at(r, c));
  const max = maxOf(rowKeys.flatMap((r) => colKeys.map((c) => value(r, c))));
  const { label: L, cell, row } = HEAT;
  const few = colKeys.length <= 6; // the usual four years fit a phone
  const cw = few ? cell : Math.max(cell, Math.min(70, (W - L) / colKeys.length));
  const width = few ? L + colKeys.length * cw + 8 : Math.max(W, L + colKeys.length * cw + 8);
  const slanted = cw < 64 && colKeys.some((c) => c.length > 6); // years fit a narrow column upright
  const head = slanted ? HEAT.slantedHead : HEAT.head; // slanted headers rise about 50 px above their anchor
  return (
    <Svg name={`Heat map of ${label(d.measure)}`} width={width} height={rowKeys.length * row + head + 6}>
      {colKeys.map((c, j) => {
        const x = L + j * cw + cw / 2;
        return <text key={c} x={x} y={head - 8} textAnchor={slanted ? "start" : "middle"} fontSize={10.5} fill="var(--arp-ink3)" transform={slanted ? `rotate(-35 ${x} ${head - 8})` : undefined}>{short(c, slanted ? 14 : 9)}{c.length > (slanted ? 14 : 9) && <title>{c}</title>}</text>;
      })}
      {rowKeys.map((r, i) => (
        <g key={r}>
          <text x={0} y={head + i * row + 17} fontSize={11.5} fill="var(--arp-ink)">{short(r, 18)}{r.length > 18 && <title>{r}</title>}</text>
          {colKeys.map((c, j) => {
            const v = value(r, c);
            const alpha = 0.08 + 0.6 * (v / max); // never so strong that the theme's text colour loses contrast
            return (
              <g key={c}>
                <rect x={L + j * cw + 1} y={head + i * row} width={cw - 2} height={row - 2} rx={2} fill={`rgba(${PETROL},${alpha})`}><title>{`${r} · ${c}: ${fmt(d.measure, v)}`}</title></rect>
                <text x={L + j * cw + cw / 2} y={head + i * row + 16} textAnchor="middle" fontSize={10.5} fill="var(--arp-ink)" className="pb-ch-mono">{fmt(d.measure, v)}</text>
              </g>
            );
          })}
        </g>
      ))}
    </Svg>
  );
}

const PANEL = { w: 300, h: 150, l: 38, t: 14, b: 26 };

/** One panel of the small multiples: the bars of one series on the scale shared by all panels, labelled by number when there are many. */
function Panel({ xs, values, max, measure, numbered }: { xs: string[]; values: number[]; max: number; measure: Measure; numbered: boolean }) {
  const { w, h, l, t, b } = PANEL;
  const slot = (w - l - 6) / xs.length;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="pb-ch-svg" role="img" aria-label={`Small multiple of ${label(measure)}`}>
      <line x1={l} x2={w - 6} y1={h - b} y2={h - b} stroke="var(--arp-line)" />
      <text x={l - 4} y={t + 4} textAnchor="end" fontSize={10} fill="var(--arp-ink3)">{fmt(measure, max)}</text>
      {xs.map((x, i) => {
        const bh = (values[i] / max) * (h - b - t);
        return (
          <g key={x}>
            <rect x={l + i * slot + 1} y={h - b - bh} width={Math.max(slot - 2, 1)} height={bh} rx={1.5} fill={PALETTE[i % PALETTE.length]}><title>{`${x}: ${fmt(measure, values[i])}`}</title></rect>
            <text x={l + i * slot + slot / 2} y={h - 8} textAnchor="middle" fontSize={10} fill="var(--arp-ink3)">{numbered ? i + 1 : short(x, Math.max(Math.floor(slot / 6), 3))}</text>
          </g>
        );
      })}
    </svg>
  );
}

function Small({ d }: { d: Data }) {
  const { xs, series, at } = grid(d);
  const numbered = xs.length > 6;
  const max = maxOf(xs.flatMap((x) => series.map((s) => at(x, s))));
  return (
    <>
      <div className="pb-ch-panels">
        {series.map((s) => (
          <figure key={s}>
            <figcaption>{short(s, 30)}</figcaption>
            <Panel xs={xs} values={xs.map((x) => at(x, s))} max={max} measure={d.measure} numbered={numbered} />
          </figure>
        ))}
      </div>
      {numbered && <ol className="pb-ch-numbers">{xs.map((x, i) => <li key={x}><b>{i + 1}</b> {x}</li>)}</ol>}
    </>
  );
}

const DRAW: Record<ChartType, (p: { d: Data }) => ReactNode> = {
  bar: ({ d }) => <Bars d={d} />,
  line: ({ d }) => <Lines d={d} />,
  ranking: ({ d }) => <Ranking d={d} />,
  lollipop: ({ d }) => <Ranking d={d} dots />,
  stacked: ({ d }) => <Stacked d={d} />,
  donut: ({ d }) => <Donut d={d} />,
  treemap: ({ d }) => <Treemap d={d} />,
  waffle: ({ d }) => <Waffle d={d} />,
  diverging: ({ d }) => <Diverging d={d} />,
  scatter: ({ d }) => <Scatter d={d} />,
  heatmap: ({ d }) => <Heatmap d={d} />,
  small: ({ d }) => <Small d={d} />,
};

export function Chart({ type, rows, measure }: { type: ChartType; rows: StatsRow[]; measure: Measure }) {
  if (!rows.length) return <p className="muted">Nothing to show.</p>;
  const Draw = DRAW[type];
  const cap = capOf(type);
  const shown = rows[0].key2 || !cap ? rows : rows.slice(0, cap);
  const used = isAdditiveChart(type) && !ADDITIVE.includes(measure) ? "items" : measure; // a share of a percentage means nothing
  return <div className="pb-ch"><Draw d={{ rows: shown, measure: used }} /></div>;
}
