import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Figure } from "./figure";
import { seriesColor } from "./marks";
import { textWidth } from "./text";

/** The reading aid of a line chart (spec chart-reading-aid-flow-waterfall, slice 1): one vertical line at the nearest point in time
 * and one box with every series at that point. It is in the page only; `Picture` alone, which files and slides use, has none. */

const BOX = 280;
const MINUS = "−";

/** The size of a change: its text without a sign, "0" when only zeros are left, "pts" instead of "%". */
function sizeOf(size: number, format: (v: number) => string): string {
  const text = format(size);
  const pts = text.endsWith("%");
  const zero = !/[1-9]/.test(text);
  if (zero) return pts ? "0 pts" : "0";
  return pts ? `${text.slice(0, -1).trimEnd()} pts` : text;
}

/** "+2.5 pts", "−1.0 pts", "0" or "" when one of the two points has no value. */
export function changeText(value: number | null, before: number | null, format: (v: number) => string): string {
  if (value === null || before === null) return "";
  const size = sizeOf(Math.abs(value - before), format);
  if (!/[1-9]/.test(size)) return size;
  return `${value < before ? MINUS : "+"}${size}`;
}

export type ReadingRow = { j: number; name: string; value: string; change: string };

/** The rows of the box at point `i`: the largest first, equal values in the order of the series, a series without a value last. */
export function readingRows({ rows, series, format }: Figure, i: number): ReadingRow[] {
  const at = rows[i].values;
  const rank = (j: number) => at[j] ?? -Infinity;
  return series
    .map((s, j) => ({ j, name: s.name, value: at[j] === null ? "–" : format(at[j]), change: i ? changeText(at[j], rows[i - 1].values[j], format) : "" }))
    .sort((a, b) => (rank(a.j) === rank(b.j) ? 0 : rank(b.j) - rank(a.j)));
}

/** What a screen reader says at point `i`: `2024: B 20.0%, A 10.0%`. */
export const readingText = (figure: Figure, i: number) =>
  `${figure.rows[i].label}: ${readingRows(figure, i).map((r) => `${r.name} ${r.value === "–" ? "no value" : r.value}`).join(", ")}`;

type Place = { left: number; slot: number; width: number };

/** Which point is picked, and the handlers that pick it. `opens`: some point opens something, so the points are buttons and the place is no slider. */
export function useReading(count: number, { left, slot, width }: Place, opens: boolean) {
  const [at, setTo] = useState<number | null>(null);
  const [scale, setScale] = useState(1); // the drawing is shown smaller than its units on a phone
  const place = useRef<HTMLDivElement>(null);
  const byPointer = useRef(false);
  const last = count - 1;
  const setAt = (to: number | null | ((now: number | null) => number | null)) => {
    setScale((place.current?.clientWidth || width) / width);
    setTo(to);
  };

  useEffect(() => { // a finger that touches outside the chart ends the box
    if (at === null) return;
    const away = (e: Event) => { if (!place.current?.contains(e.target as Node)) setTo(null); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [at]);

  const pick = (e: PointerEvent) => {
    const box = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - box.left) * width) / (box.width || width) - left;
    if (x < 0 || x > slot * count) return setAt(null);
    setAt(Math.min(last, Math.floor(x / slot)));
  };
  const moves = { onPointerMove: pick, onPointerDown: (e: PointerEvent) => { byPointer.current = true; pick(e); }, onPointerLeave: (e: PointerEvent) => e.pointerType === "mouse" && setAt(null) };
  const keys = (e: KeyboardEvent) => {
    const now = at ?? last;
    const to: Record<string, number | null> = { ArrowLeft: Math.max(0, now - 1), ArrowRight: Math.min(last, now + 1), Home: 0, End: last, Escape: null };
    if (!(e.key in to)) return;
    e.preventDefault();
    setAt(to[e.key]);
  };
  const slider = {
    ref: place, tabIndex: 0, role: "slider", onKeyDown: keys,
    onFocus: () => { if (!byPointer.current) setAt((a) => a ?? last); byPointer.current = false; },
    onBlur: () => setAt(null),
  };
  const buttons = {
    ref: place,
    onFocus: (e: { target: EventTarget }) => { const n = (e.target as Element).closest("[data-at]")?.getAttribute("data-at"); if (n) setAt(Number(n)); },
    onBlur: () => setAt(null),
  };
  return { at, scale, props: { ...moves, ...(opens ? buttons : slider) } };
}

/** The vertical line and the marked label on the axis; `top` and `bottom` are the ends of the line, `y` the middle of the label. */
export function ReadingMark({ x, label, top, bottom, y }: { x: number; label: string; top: number; bottom: number; y: number }) {
  return (
    <g className="rl-line" style={{ transform: `translateX(${x}px)` }}>
      <line y1={top} y2={bottom} />
      <rect x={-textWidth(label) / 2 - 8} y={y - 12} width={textWidth(label) + 16} height={24} rx={12} />
      <text className="rl-now" y={y + 5} textAnchor="middle">{label}</text>
    </g>
  );
}

/** The box beside the line, or left of it where there is no room; never outside the chart. `scale` is the CSS size of one unit of the drawing. */
export function ReadingBox({ figure, at, x, width, scale }: { figure: Figure; at: number; x: number; width: number; scale: number }) {
  const wide = Math.min(BOX, width * 0.62);
  const beside = x + 14 + wide <= width ? x + 14 : Math.max(0, x - 14 - wide);
  return (
    <div className="rl-box" aria-hidden="true" style={{ width: wide * scale, transform: `translateX(${beside * scale}px)` }}>
      <strong>{figure.rows[at].label}</strong>
      {readingRows(figure, at).map((r) => (
        <div key={r.j}><i style={{ background: seriesColor(figure, r.j) }} /><span title={r.name}>{r.name}</span><b>{r.value}</b><em>{r.change}</em></div>
      ))}
      {at > 0 && <p>Right: change from {figure.rows[at - 1].label}</p>}
    </div>
  );
}
