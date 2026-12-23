import type { Dot, FigureRow } from "./figure";
import { RowMarks, SeriesLegend, Svg, seriesColor, type Drawing } from "./marks";
import { cut, textWidth } from "./text";

/** The scatter chart: two facts of each row against each other, a third as the size of its dot. */

type Point = { row: FigureRow; j: number; dot: Dot; x: number; y: number; r: number };
type Rect = { left: number; top: number; right: number; bottom: number };

const HEIGHT = 340;
const LEFT = 56;
const FLOOR = HEIGHT - 52;
const MOST_DOTS = 300;
const MOST_NAMES = 14;

const known = (dot: Dot | null): dot is { x: number; y: number; size: number } => dot !== null && dot.x !== null && dot.y !== null;
const overlap = (a: Rect, b: Rect) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

/** Names beside the largest dots, right, left, above or below, wherever they touch no other name and no other dot. */
function names(points: Point[], width: number) {
  const placed: { key: string; text: string; x: number; y: number; area: Rect }[] = [];
  const seen = new Set<string>();
  const dots = points.slice(0, 60).map((p) => ({ p, area: { left: p.x - p.r, right: p.x + p.r, top: p.y - p.r, bottom: p.y + p.r } }));
  for (const p of points.slice(0, 40)) {
    if (placed.length === MOST_NAMES) break;
    if (seen.has(p.row.key)) continue;
    const text = cut(p.row.label, 170);
    const wide = textWidth(text);
    const away = p.r + 5;
    const spots = [[p.x + away, p.y + 5], [p.x - away - wide, p.y + 5], [p.x - wide / 2, p.y - away], [p.x - wide / 2, p.y + away + 11]];
    const free = spots.map(([x, y]) => ({ key: p.row.key, text, x, y, area: { left: x - 4, right: x + wide + 4, top: y - 12, bottom: y + 3 } })).find(({ x, area }) =>
      x >= LEFT && x + wide <= width && area.top >= 0 && area.bottom <= FLOOR
      && !placed.some((q) => overlap(q.area, area)) && !dots.some((d) => d.p !== p && overlap(d.area, area)));
    if (!free) continue;
    placed.push(free);
    seen.add(p.row.key);
  }
  return placed;
}

/** The vertical scale is a square root, so many small values and a few very large ones both stay readable. */
export function Scatter({ figure, width }: Drawing) {
  const { rows, scatter, title } = figure;
  if (!scatter) return null;
  const all = rows.flatMap((row) => (row.dots ?? []).flatMap((dot, j) => (known(dot) ? [{ row, j, dot }] : [])));
  const shown = all.sort((a, b) => b.dot.size - a.dot.size).slice(0, MOST_DOTS);
  if (!shown.length) return <p className="wg-note">{scatter.empty}</p>;
  const from = Math.floor(Math.min(...shown.map((p) => p.dot.x)));
  const to = Math.max(from + 1, Math.ceil(Math.max(...shown.map((p) => p.dot.x))));
  const top = scatter.top ?? Math.ceil(Math.max(...shown.map((p) => p.dot.y), 1) / 100) * 100;
  const biggest = shown[0].dot.size || 1;
  const xAt = (v: number) => LEFT + 14 + ((width - LEFT - 42) * (v - from)) / (to - from);
  const yAt = (v: number) => 16 + (HEIGHT - 76) * (1 - Math.sqrt(Math.max(v, 0) / top));
  const points: Point[] = shown.map((p) => ({ ...p, x: xAt(p.dot.x), y: yAt(p.dot.y), r: 4 + Math.sqrt(p.dot.size / biggest) * 11 }));
  return (
    <>
      <SeriesLegend figure={figure} />
      <p className="wg-note">{scatter.note}</p>
      <Svg title={title} width={width} height={HEIGHT}>
        {[0, 0.0625, 0.25, 0.5625, 1].map((part) => (
          <g key={part}>
            <line className="wg-axis" x1={LEFT} x2={width} y1={yAt(part * top)} y2={yAt(part * top)} />
            <text x={LEFT - 8} y={yAt(part * top) + 5} textAnchor="end">{scatter.formatY(part * top)}</text>
          </g>
        ))}
        {Array.from({ length: to - from + 1 }, (_, i) => from + i).map((v) => <text key={v} x={xAt(v)} y={HEIGHT - 36} textAnchor="middle">{scatter.formatX?.(v) ?? v}</text>)}
        <text x={(width + LEFT) / 2} y={HEIGHT - 10} textAnchor="middle">{scatter.across}</text>
        {points.map((p) => (
          <RowMarks figure={figure} key={`${p.row.key} ${p.j}`} row={p.row} area={[p.x - p.r, p.y - p.r, 2 * p.r, 2 * p.r]}>
            <circle className="wg-dot" cx={p.x} cy={p.y} r={p.r} fill={seriesColor(figure, p.j)} fillOpacity={0.72}
              data-tip={`${p.row.label}${figure.series.length > 1 ? `, ${figure.series[p.j].name}` : ""}\n${scatter.tip(p.dot)}`} />
          </RowMarks>
        ))}
        {names(points, width).map((n) => <text key={n.key} className="wg-name" x={n.x} y={n.y}>{n.text}</text>)}
      </Svg>
    </>
  );
}
