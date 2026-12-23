import type { ReactNode } from "react";
import "../../styles/charts.css";

/** The charts of the voting screens: hand-drawn SVG over plain rows, no chart library. The widgets of Portfolios have their own drawing in
 * `widget/WidgetChart.tsx`; don't mix the two. */

/** `split`: the chart can show a second grouping (series, columns, panels); `needsSplit`: it cannot without one;
 * `additive`: parts of a whole, so only measures that add up (a percentage does not); `pair`: it draws two values of each row against each other. */
export const CHARTS = [
  { id: "bar", label: "Bars", split: true },
  { id: "line", label: "Lines", split: true },
  { id: "ranking", label: "Ranking bars" },
  { id: "lollipop", label: "Lollipop ranking" },
  { id: "stacked", label: "Stacked share", split: true, additive: true },
  { id: "donut", label: "Donut", additive: true },
  { id: "treemap", label: "Treemap", pair: true },
  { id: "waffle", label: "Waffle", additive: true },
  { id: "diverging", label: "For vs against", pair: true },
  { id: "scatter", label: "Scatter", pair: true },
  { id: "heatmap", label: "Heat map", split: true, needsSplit: true },
  { id: "small", label: "Small multiples", split: true, needsSplit: true },
] as const;
export type ChartType = (typeof CHARTS)[number]["id"];

/** `values` holds one number per series, or one number when the chart has no series. */
export type ChartRow = { label: string; values: number[] };

export type ChartProps = {
  type: ChartType;
  rows: ChartRow[];
  /** What the values measure, for example `Items`. */
  name: string;
  /** The names of a second grouping, or of the two values of a `pair` chart. */
  series?: string[];
  /** `i` is the index of the value in its row. */
  format: (v: number, i: number) => string;
  colors?: string[];
  /** The tooltip of a treemap box or a scatter dot. */
  tip?: (row: ChartRow) => string;
};

const PALETTE = ["#4F7CAC", "#2E9AA6", "#8B6BBF", "#3B7DD8", "#2E8B62", "#7C8F3E", "#C0525A", "#7F93AA", "#5A5FC0", "#B06A94"]; // readable on the light and the dark theme
const short = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const maxOf = (values: number[]) => Math.max(...values, 1);

/** How many groups a chart draws without a second grouping; heat maps draw them all. */
export const capOf = (type: ChartType): number | undefined => ({ bar: 12, line: 12 } as Partial<Record<ChartType, number>>)[type];

type Data = Omit<ChartProps, "type" | "colors"> & { color: (i: number) => string };
type Part = { name: string; v: number };

/** The colour of a chart that needs only one. */
const accent = (d: Data) => d.color(1);
const seriesOf = (d: Data) => d.series ?? [d.name];
const tipOf = (d: Data, row: ChartRow) => d.tip?.(row) ?? `${row.label}: ${seriesOf(d).map((s, i) => `${s} ${d.format(row.values[i], i)}`).join(", ")}`;
const allValues = (d: Data) => d.rows.flatMap((r) => r.values);
const largestFirst = (rows: ChartRow[]) => [...rows].sort((a, b) => b.values[0] - a.values[0]);

/** The `n` largest groups and one `Other` part with the rest, so the parts add up to the whole. */
function partsWithOther(rows: ChartRow[], n: number): Part[] {
  const sorted = largestFirst(rows);
  const parts = sorted.slice(0, n).map((r) => ({ name: r.label, v: Math.max(r.values[0], 0) }));
  const rest = sorted.slice(n).reduce((a, r) => a + Math.max(r.values[0], 0), 0);
  return rest > 0 ? [...parts, { name: "Other", v: rest }] : parts;
}

const W = 560;
const H = 240;
const PAD = { l: 44, r: 14, t: 24, b: 34 };

function Legend({ names, color }: { names: string[]; color: Data["color"] }) {
  if (names.length < 2) return null;
  return (
    <div className="pb-ch-legend">
      {names.map((n, i) => <span key={n}><i style={{ background: color(i) }} />{n}</span>)}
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

const TICKS = [0, 0.5, 1];
const tickText = (max: number, f: number, format: (v: number) => string) => format(Math.round(max * f * 100) / 100);

/** The space left of the plot: wide enough for the longest label of the value axis. */
const leftFor = (max: number, format: (v: number) => string) => Math.max(PAD.l, ...TICKS.map((f) => tickText(max, f, format).length * 6 + 8));

function Axes({ max, format, left, width = W }: { max: number; format: (v: number) => string; left: number; width?: number }) {
  const y = (f: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - f);
  return (
    <>
      {TICKS.map((f) => (
        <g key={f}>
          <line x1={left} x2={width - PAD.r} y1={y(f)} y2={y(f)} stroke="var(--arp-line)" strokeDasharray={f ? "3 3" : undefined} />
          <text x={left - 6} y={y(f) + 3} textAnchor="end" fontSize={10} fill="var(--arp-ink3)">{tickText(max, f, format)}</text>
        </g>
      ))}
    </>
  );
}

function Bars({ d }: { d: Data }) {
  const series = seriesOf(d);
  const max = maxOf(allValues(d));
  const width = widthFor(d.rows.length);
  const format = (v: number) => d.format(v, 0);
  const left = leftFor(max, format);
  const slot = (width - left - PAD.r) / Math.max(d.rows.length, 1);
  const bw = Math.min(34, (slot * 0.72) / series.length);
  const base = H - PAD.b;
  return (
    <>
      <Svg name={`Bar chart of ${d.name}`} width={width} height={heightFor(slot)}>
        <Axes max={max} format={format} left={left} width={width} />
        {d.rows.map((row, i) => (
          <g key={row.label}>
            {series.map((s, j) => {
              const v = row.values[j];
              const h = (v / max) * (base - PAD.t);
              const px = left + i * slot + slot / 2 - (series.length * bw) / 2 + j * bw;
              return (
                <rect key={s} x={px} y={base - h} width={bw - 2} height={h} rx={2} fill={d.color(series.length === 1 ? i : j)}>
                  <title>{`${row.label} · ${s}: ${d.format(v, j)}`}</title>
                </rect>
              );
            })}
            <XLabel x={left + i * slot + slot / 2} text={row.label} slot={slot} />
          </g>
        ))}
      </Svg>
      <Legend names={series} color={d.color} />
    </>
  );
}

function Lines({ d }: { d: Data }) {
  const series = seriesOf(d);
  const lineColor = (j: number) => d.color(j + 1); // a single line gets the accent
  const max = maxOf(allValues(d));
  const width = widthFor(d.rows.length);
  const format = (v: number) => d.format(v, 0);
  const left = leftFor(max, format);
  const slot = (width - left - PAD.r) / Math.max(d.rows.length, 1);
  const xAt = (i: number) => left + (i + 0.5) * slot; // half a slot in from the axis, like the bars, so the first label stays inside
  const yAt = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / max);
  return (
    <>
      <Svg name={`Line chart of ${d.name}`} width={width} height={heightFor(slot)}>
        <Axes max={max} format={format} left={left} width={width} />
        {series.map((s, j) => {
          const color = lineColor(j);
          return (
            <g key={s}>
              <polyline fill="none" stroke={color} strokeWidth={2.5} points={d.rows.map((row, i) => `${xAt(i)},${yAt(row.values[j])}`).join(" ")} />
              {d.rows.map((row, i) => (
                <circle key={row.label} cx={xAt(i)} cy={yAt(row.values[j])} r={3.6} fill={color}><title>{`${row.label} · ${s}: ${d.format(row.values[j], j)}`}</title></circle>
              ))}
            </g>
          );
        })}
        {d.rows.map((row, i) => <XLabel key={row.label} x={xAt(i)} text={row.label} slot={slot} />)}
      </Svg>
      <Legend names={series} color={lineColor} />
    </>
  );
}

function Ranking({ d, dots }: { d: Data; dots?: boolean }) {
  const rows = largestFirst(d.rows).slice(0, 15);
  const max = maxOf(rows.map((r) => r.values[0]));
  const L = 190;
  const rowH = 24;
  const x = (v: number) => L + (v / max) * (W - L - 70);
  return (
    <Svg name={`${dots ? "Lollipop" : "Ranking"} chart of ${d.name}`} height={rows.length * rowH + 8}>
      {rows.map(({ label, values: [v] }, i) => {
        const y = i * rowH + 14;
        return (
          <g key={label}>
            <text x={0} y={y + 3} fontSize={11.5} fill="var(--arp-ink)">{short(label, 24)}</text>
            {dots ? (
              <>
                <line x1={L} x2={x(v)} y1={y} y2={y} stroke={accent(d)} strokeWidth={2} />
                <circle cx={x(v)} cy={y} r={5} fill={accent(d)}><title>{`${label}: ${d.format(v, 0)}`}</title></circle>
              </>
            ) : (
              <rect x={L} y={y - 5} width={Math.max(2, x(v) - L)} height={10} rx={2} fill={d.color(i)}><title>{`${label}: ${d.format(v, 0)}`}</title></rect>
            )}
            <text x={x(v) + 9} y={y + 3} fontSize={11} fill="var(--arp-ink2)" className="pb-ch-mono">{d.format(v, 0)}</text>
          </g>
        );
      })}
    </Svg>
  );
}

function Stacked({ d }: { d: Data }) {
  const { series, rows } = d;
  const bars = series
    ? rows.map((r) => ({ name: r.label, parts: series.map((s, j) => ({ name: s, v: r.values[j] })) }))
    : [{ name: "", parts: partsWithOther(rows, 9) }];
  const L = series ? 90 : 0;
  return (
    <>
      <Svg name={`Stacked share of ${d.name}`} height={bars.length * 30 + 8}>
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
                return <rect key={p.name} x={x} y={i * 30 + 6} width={Math.max(w, 0)} height={18} fill={d.color(j)}><title>{`${b.name ? `${b.name} · ` : ""}${p.name}: ${d.format(p.v, 0)} (${((p.v / total) * 100).toFixed(1)}%)`}</title></rect>;
              })}
            </g>
          );
        })}
      </Svg>
      <Legend names={series ?? bars[0].parts.map((p) => p.name)} color={d.color} />
    </>
  );
}

function Donut({ d }: { d: Data }) {
  const parts = partsWithOther(d.rows, 7);
  const total = parts.reduce((a, p) => a + p.v, 0) || 1;
  const c = 2 * Math.PI * 54;
  let offset = 0;
  return (
    <div className="pb-ch-donut">
      <svg viewBox="0 0 148 148" className="pb-ch-donut-svg" role="img" aria-label={`Donut chart of ${d.name}`}>
        <circle cx={74} cy={74} r={54} fill="none" stroke="var(--arp-line)" strokeWidth={20} opacity={0.3} />
        {parts.map((p, i) => {
          const len = (p.v / total) * c;
          const o = offset;
          offset += len;
          return <circle key={p.name} cx={74} cy={74} r={54} fill="none" stroke={d.color(i)} strokeWidth={20} strokeDasharray={`${Math.max(len, 0.5)} ${c}`} strokeDashoffset={-o} transform="rotate(-90 74 74)"><title>{`${p.name}: ${d.format(p.v, 0)}`}</title></circle>;
        })}
        <text x={74} y={72} textAnchor="middle" fontSize={14} fontWeight={600} fill="var(--arp-ink)" className="pb-ch-mono">{d.format(total, 0)}</text>
        <text x={74} y={87} textAnchor="middle" fontSize={9.5} fill="var(--arp-ink3)">{d.name}</text>
      </svg>
      <ul className="pb-ch-key">
        {parts.map((p, i) => <li key={p.name}><i style={{ background: d.color(i) }} /><span>{p.name}</span><b className="pb-ch-mono">{d.format(p.v, 0)} ({((p.v / total) * 100).toFixed(1)}%)</b></li>)}
      </ul>
    </div>
  );
}

type Box = { row: ChartRow; x: number; y: number; w: number; h: number };
/** Splits the rows (largest first) into two halves of about equal weight, along the longer side, until one row is left. */
function layout(rows: ChartRow[], x: number, y: number, w: number, h: number): Box[] {
  if (rows.length === 1) return [{ row: rows[0], x, y, w, h }];
  const total = rows.reduce((a, r) => a + r.values[0], 0);
  let k = 1;
  let head = rows[0].values[0];
  while (k < rows.length - 1 && head + rows[k].values[0] <= total / 2) head += rows[k++].values[0];
  const f = head / total;
  return w >= h
    ? [...layout(rows.slice(0, k), x, y, w * f, h), ...layout(rows.slice(k), x + w * f, y, w * (1 - f), h)]
    : [...layout(rows.slice(0, k), x, y, w, h * f), ...layout(rows.slice(k), x, y + h * f, w, h * (1 - f))];
}

function Treemap({ d }: { d: Data }) {
  const rows = largestFirst(d.rows.filter((r) => r.values[0] > 0)).slice(0, 24);
  if (!rows.length) return null;
  const [size, shade] = seriesOf(d).map((s) => s.toLowerCase());
  const top = maxOf(rows.map((r) => r.values[1]));
  return (
    <>
    <Svg name={`Treemap: size is ${size}, colour is ${shade}`}>
      {layout(rows, 0, 0, W, H).map(({ row, x, y, w, h }) => (
        <g key={row.label}>
          <rect x={x + 1} y={y + 1} width={Math.max(w - 2, 0)} height={Math.max(h - 2, 0)} rx={3} fill={accent(d)} fillOpacity={0.18 + 0.72 * (row.values[1] / top)} stroke="var(--arp-line)">
            <title>{tipOf(d, row)}</title>
          </rect>
          {w > 70 && h > 34 && (
            <>
              <text x={x + 8} y={y + 18} fontSize={11.5} fill="var(--arp-ink)">{short(row.label, Math.floor(w / 7))}</text>
              <text x={x + 8} y={y + 33} fontSize={10.5} fill="var(--arp-ink2)" className="pb-ch-mono">{d.format(row.values[1], 1)}</text>
            </>
          )}
        </g>
      ))}
    </Svg>
    <p className="muted">{`Size is ${size}; the stronger the colour, the higher the ${shade}.`}</p>
    </>
  );
}

function Waffle({ d }: { d: Data }) {
  const parts = partsWithOther(d.rows, 5);
  const total = parts.reduce((a, p) => a + p.v, 0) || 1;
  const counts = parts.map((p) => Math.floor((p.v / total) * 100));
  let spare = 100 - counts.reduce((a, c) => a + c, 0);
  [...parts.keys()].sort((a, b) => ((parts[b].v / total) * 100) % 1 - ((parts[a].v / total) * 100) % 1).forEach((i) => { if (spare-- > 0) counts[i] += 1; });
  const cells = counts.flatMap((c, i) => Array.from({ length: c }, () => i));
  return (
    <div className="pb-ch-donut">
      <svg viewBox="0 0 150 150" className="pb-ch-donut-svg" role="img" aria-label={`Waffle chart of ${d.name}`}>
        {cells.map((p, i) => (
          <rect key={i} x={(i % 10) * 15} y={Math.floor(i / 10) * 15} width={13} height={13} rx={2} fill={d.color(p)}><title>{`${parts[p].name}: ${d.format(parts[p].v, 0)}`}</title></rect>
        ))}
      </svg>
      <ul className="pb-ch-key">
        {parts.map((p, i) => <li key={p.name}><i style={{ background: d.color(i) }} /><span>{p.name}</span><b className="pb-ch-mono">{counts[i]}%</b></li>)}
      </ul>
    </div>
  );
}

function Diverging({ d }: { d: Data }) {
  const rows = d.rows.slice(0, 15);
  const max = maxOf(rows.flatMap((r) => r.values));
  const [left, right] = seriesOf(d);
  const L = 170;
  const mid = L + (W - L) / 2;
  const half = (W - L) / 2 - 56;
  return (
    <>
      <Svg name={`Diverging bars: ${d.name} ${left.toLowerCase()} left, ${right.toLowerCase()} right`} height={rows.length * 24 + 8}>
        <line x1={mid} x2={mid} y1={0} y2={rows.length * 24} stroke="var(--arp-line)" />
        {rows.map(({ label, values: [l, r] }, i) => {
          const a = (l / max) * half;
          const f = (r / max) * half;
          const y = i * 24 + 14;
          return (
            <g key={label}>
              <text x={0} y={y + 3} fontSize={11.5} fill="var(--arp-ink)">{short(label, 26)}</text>
              <rect x={mid - a} y={y - 5} width={a} height={10} rx={2} fill={d.color(0)}><title>{`${label}: ${d.format(l, 0)} ${left.toLowerCase()}`}</title></rect>
              <rect x={mid} y={y - 5} width={f} height={10} rx={2} fill={d.color(1)}><title>{`${label}: ${d.format(r, 1)} ${right.toLowerCase()}`}</title></rect>
              <text x={mid - a - 5} y={y + 3} textAnchor="end" fontSize={10.5} fill="var(--arp-ink2)" className="pb-ch-mono">{d.format(l, 0)}</text>
              <text x={mid + f + 5} y={y + 3} fontSize={10.5} fill="var(--arp-ink2)" className="pb-ch-mono">{d.format(r, 1)}</text>
            </g>
          );
        })}
      </Svg>
      <Legend names={[left, right]} color={d.color} />
    </>
  );
}

function Scatter({ d }: { d: Data }) {
  const rows = d.rows.filter((r) => r.values[0] > 0);
  const [across, up] = seriesOf(d);
  const maxX = maxOf(rows.map((r) => r.values[0]));
  const maxY = maxOf(rows.map((r) => r.values[1]));
  const format = (v: number) => d.format(v, 1);
  const left = leftFor(maxY, format);
  const x = (v: number) => left + (v / maxX) * (W - left - PAD.r - 30);
  const y = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / maxY);
  const named = new Set(largestFirst(rows).slice(0, 3).concat([...rows].sort((a, b) => b.values[1] - a.values[1]).slice(0, 1)).map((r) => r.label));
  return (
    <Svg name={`Scatter: ${across.toLowerCase()} on the horizontal axis, ${up.toLowerCase()} on the vertical axis`}>
      <Axes max={maxY} format={format} left={left} />
      <text x={W - PAD.r} y={H - 12} textAnchor="end" fontSize={10.5} fill="var(--arp-ink3)">{across} (up to {d.format(maxX, 0)})</text>
      {rows.map((r) => (
        <g key={r.label}>
          <circle cx={x(r.values[0])} cy={y(r.values[1])} r={5} fill={accent(d)} fillOpacity={0.75} stroke="var(--arp-ink)" strokeWidth={0.6}><title>{tipOf(d, r)}</title></circle>
          {named.has(r.label) && (
            <text x={x(r.values[0]) + (x(r.values[0]) > W * 0.6 ? -8 : 8)} y={y(r.values[1]) + 3} textAnchor={x(r.values[0]) > W * 0.6 ? "end" : "start"} fontSize={10.5} fill="var(--arp-ink2)">{short(r.label, 18)}</text>
          )}
        </g>
      ))}
    </Svg>
  );
}

const HEAT = { label: 120, cell: 56, head: 50, slantedHead: 74, row: 26 };

/** Groups as rows and the second grouping as columns; the longer of the two runs down so the headers never overprint. */
function Heatmap({ d }: { d: Data }) {
  const labels = d.rows.map((r) => r.label);
  const series = seriesOf(d);
  const flip = series.length > labels.length;
  const rowKeys = flip ? series : labels;
  const colKeys = flip ? labels : series;
  const value = (i: number, j: number) => (flip ? d.rows[j].values[i] : d.rows[i].values[j]);
  const max = maxOf(allValues(d));
  const { label: L, cell, row } = HEAT;
  const few = colKeys.length <= 6; // the usual four years fit a phone
  const cw = few ? cell : Math.max(cell, Math.min(70, (W - L) / colKeys.length));
  const width = few ? L + colKeys.length * cw + 8 : Math.max(W, L + colKeys.length * cw + 8);
  const slanted = cw < 64 && colKeys.some((c) => c.length > 6); // years fit a narrow column upright
  const head = slanted ? HEAT.slantedHead : HEAT.head; // slanted headers rise about 50 px above their anchor
  return (
    <Svg name={`Heat map of ${d.name}`} width={width} height={rowKeys.length * row + head + 6}>
      {colKeys.map((c, j) => {
        const x = L + j * cw + cw / 2;
        return <text key={c} x={x} y={head - 8} textAnchor={slanted ? "start" : "middle"} fontSize={10.5} fill="var(--arp-ink3)" transform={slanted ? `rotate(-35 ${x} ${head - 8})` : undefined}>{short(c, slanted ? 14 : 9)}{c.length > (slanted ? 14 : 9) && <title>{c}</title>}</text>;
      })}
      {rowKeys.map((r, i) => (
        <g key={r}>
          <text x={0} y={head + i * row + 17} fontSize={11.5} fill="var(--arp-ink)">{short(r, 18)}{r.length > 18 && <title>{r}</title>}</text>
          {colKeys.map((c, j) => {
            const v = value(i, j);
            const alpha = 0.08 + 0.6 * (v / max); // never so strong that the theme's text colour loses contrast
            return (
              <g key={c}>
                <rect x={L + j * cw + 1} y={head + i * row} width={cw - 2} height={row - 2} rx={2} fill={accent(d)} fillOpacity={alpha}><title>{`${r} · ${c}: ${d.format(v, flip ? i : j)}`}</title></rect>
                <text x={L + j * cw + cw / 2} y={head + i * row + 16} textAnchor="middle" fontSize={10.5} fill="var(--arp-ink)" className="pb-ch-mono">{d.format(v, flip ? i : j)}</text>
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
function Panel({ d, series, max, numbered }: { d: Data; series: number; max: number; numbered: boolean }) {
  const { w, h, l, t, b } = PANEL;
  const slot = (w - l - 6) / d.rows.length;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="pb-ch-svg" role="img" aria-label={`Small multiple of ${d.name}`}>
      <line x1={l} x2={w - 6} y1={h - b} y2={h - b} stroke="var(--arp-line)" />
      <text x={l - 4} y={t + 4} textAnchor="end" fontSize={10} fill="var(--arp-ink3)">{d.format(max, series)}</text>
      {d.rows.map(({ label, values }, i) => {
        const v = values[series];
        const bh = (v / max) * (h - b - t);
        return (
          <g key={label}>
            <rect x={l + i * slot + 1} y={h - b - bh} width={Math.max(slot - 2, 1)} height={bh} rx={1.5} fill={d.color(i)}><title>{`${label}: ${d.format(v, series)}`}</title></rect>
            <text x={l + i * slot + slot / 2} y={h - 8} textAnchor="middle" fontSize={10} fill="var(--arp-ink3)">{numbered ? i + 1 : short(label, Math.max(Math.floor(slot / 6), 3))}</text>
          </g>
        );
      })}
    </svg>
  );
}

function Small({ d }: { d: Data }) {
  const numbered = d.rows.length > 6;
  const max = maxOf(allValues(d));
  return (
    <>
      <div className="pb-ch-panels">
        {seriesOf(d).map((s, j) => (
          <figure key={s}>
            <figcaption>{short(s, 30)}</figcaption>
            <Panel d={d} series={j} max={max} numbered={numbered} />
          </figure>
        ))}
      </div>
      {numbered && <ol className="pb-ch-numbers">{d.rows.map((r, i) => <li key={r.label}><b>{i + 1}</b> {r.label}</li>)}</ol>}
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

export function Chart({ type, rows, colors = PALETTE, ...rest }: ChartProps) {
  if (!rows.length) return <p className="muted">Nothing to show.</p>;
  const Draw = DRAW[type];
  const shown = rest.series ? rows : rows.slice(0, capOf(type));
  return <div className="pb-ch"><Draw d={{ ...rest, rows: shown, color: (i) => colors[i % colors.length] }} /></div>;
}
