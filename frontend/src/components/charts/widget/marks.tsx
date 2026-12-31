import type { ReactNode } from "react";
import type { Figure, FigureRow } from "./figure";
import { isCut, twoLines } from "./text";

/** The pieces every widget chart is made of. `data-tip` is the text WidgetChart shows beside the pointer. */

/** `width` is the real width in pixels, so text keeps its size; `values`: write the numbers on the chart;
 * `reading`: a line chart on a page, which has the reading aid (`reading.tsx`). */
export type Drawing = { figure: Figure; width: number; values: boolean; reading?: boolean };

export const seriesColor = (figure: Figure, j: number) => `var(--c${figure.series[j].color})`;
/** The colour of a part of a whole; everything after the fifth is grey. */
export const partColor = (i: number) => `var(--c${Math.min(i, 5)})`;
/** The same colour, dark enough for white text on it. */
export const partArea = (i: number) => `var(--d${Math.min(i, 5)})`;

/** The room for the labels beside the rows: about a third of the chart, more where a label would be cut off otherwise. */
export function labelWidth(width: number, labels: string[]): number {
  const rooms = [[190, 0.36], [230, 0.42], [270, 0.48]].map(([most, part]) => Math.min(most, width * part));
  return rooms.find((room) => !labels.some((label) => isCut(label, room - 14))) ?? rooms[0];
}
export const present = (values: (number | null)[]) => values.filter((v): v is number => v !== null);
export const largest = (figure: Figure) => figure.max ?? Math.max(...figure.rows.flatMap((r) => [...present(r.values), r.target ?? 0]), 1e-9);

export const tipOf = ({ series, format }: Figure, row: FigureRow, j: number) =>
  `${row.label}${series.length > 1 ? `, ${series[j].name}` : ""}\n${row.text?.[j] ?? format(row.values[j] ?? 0)}${j === 0 && row.target !== undefined ? `, target ${format(row.target)}` : ""}`;

export function Svg({ title, width, height, children }: { title: string; width: number; height: number; children: ReactNode }) {
  return <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="group" aria-label={title}>{children}</svg>;
}

type Anchor = "start" | "middle" | "end";

/** A label of one or two lines, centred on `y`. */
export function Label({ x, y, text, max, anchor = "start" }: { x: number; y: number; text: string; max: number; anchor?: Anchor }) {
  const lines = twoLines(text, max);
  return lines.map((line, i) => <text key={i} x={x} y={y + 5 + (i - (lines.length - 1) / 2) * 16} textAnchor={anchor}>{line}</text>);
}

export function Value({ x, y, anchor, children }: { x: number; y: number; anchor?: Anchor; children: ReactNode }) {
  return <text className="wg-value" x={x} y={y} textAnchor={anchor}>{children}</text>;
}

export function Box({ x, y, width, height, fill, tip, opacity, onClick }: { x: number; y: number; width: number; height: number; fill: string; tip: string; opacity?: number; onClick?: () => void }) {
  return <rect x={x} y={y} width={Math.max(width, 0)} height={Math.max(height, 0)} rx={2} fill={fill} fillOpacity={opacity} data-tip={tip} onClick={onClick} />;
}

/** What a screen reader says for a row: `Utilities, 62.5%`, with several series `Utilities, Fund One 62.5%, Fund Two 40.0%`. */
const spoken = ({ series, format }: Figure, { label, values, text }: FigureRow) =>
  [label, ...values.map((v, j) => `${series.length > 1 ? `${series[j].name} ` : ""}${text?.[j] ?? (v === null ? "no value" : format(v))}`)].join(", ");

/** The marks of one row. When the row opens something they are one button over the given area. */
export function RowMarks({ figure, row, area, children }: { figure: Figure; row: FigureRow; area: [x: number, y: number, width: number, height: number]; children: ReactNode }) {
  const { onOpen } = row;
  if (!onOpen) return <g>{children}</g>;
  const [x, y, width, height] = area;
  return (
    <g role="button" tabIndex={0} aria-label={spoken(figure, row)} onClick={onOpen}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(); } }}>
      <rect className="wg-hit" x={x} y={y} width={width} height={height} />
      {children}
    </g>
  );
}

/** `onOpen`: makes a name a button. */
export function Legend({ names, color, onOpen }: { names: string[]; color: (i: number) => string; onOpen?: (i: number) => (() => void) | undefined }) {
  return (
    <div className="wg-legend">
      {names.map((name, i) => {
        const open = onOpen?.(i);
        const content = <><i style={{ background: color(i) }} />{name}</>;
        return open ? <button key={i} type="button" onClick={open}>{content}</button> : <span key={i}>{content}</span>;
      })}
    </div>
  );
}

/** The legend of the series; one series needs none. */
export function SeriesLegend({ figure }: { figure: Figure }) {
  return figure.series.length > 1 ? <Legend names={figure.series.map((s) => s.name)} color={(j) => seriesColor(figure, j)} /> : null;
}
