import { ticks } from "./text";

/** The numbers of a waterfall chart and the words for them. The drawing is in `Waterfall.tsx`. */
export type Fall = { start: [name: string, level: number]; steps: [name: string, change: number][]; end: [name: string, level: number] };
/** `change` is the step as it was given; a total has none. */
export type Bar = { name: string; from: number; to: number; total: boolean; change?: number };
/** Writes a number that is not negative, without a sign: `1,240`. */
export type Say = (value: number) => string;

const clean = (v: number) => Number(v.toPrecision(12)); // 0.1 + 0.2 is 0.3

export function bars({ start, steps, end }: Fall): Bar[] {
  let at = start[1];
  return [
    { name: start[0], from: 0, to: at, total: true },
    ...steps.map(([name, by]) => ({ name, from: at, to: (at = clean(at + by)), total: false, change: by })),
    { name: end[0], from: 0, to: end[1], total: true },
  ];
}

/** A number with its sign: a minus where it is below zero, a plus before a step up. A number that is written as 0 has no sign. */
export function signed(value: number, say: Say, plus = false): string {
  const text = say(Math.abs(value));
  return /[1-9]/.test(text) ? `${value < 0 ? "−" : plus ? "+" : ""}${text}` : "0";
}
export const textOf = (b: Bar, say: Say) => (b.total ? signed(b.to, say) : signed(b.to - b.from, say, true));

/** The axis starts at zero (or below it), unless the lowest level is above 60 % of the highest: then the steps would be too small to see. */
export function axis(list: Bar[]) {
  const levels = list.map((b) => b.to), [least, most] = [Math.min(...levels), Math.max(...levels)];
  const high = Math.max(0, most), cut = least > 0 && least > most * 0.6;
  const marks = ticks(high, cut ? least - (most - least) * 0.5 : Math.min(0, least)).map(clean);
  return { marks, cut: marks[0] > 0 };
}

export const tipOf = (b: Bar, say: Say) =>
  b.total ? `${b.name}\n${textOf(b, say)}` : `${b.name}\n${textOf(b, say)}\nfrom ${signed(b.from, say)} to ${signed(b.to, say)}`;

/** The table of the chart: no change on the first and last row. */
export const tableOf = (list: Bar[], say: Say) =>
  list.map((b) => [b.name, b.total ? "" : textOf(b, say), signed(b.to, say)] as const);

/** The numbers as they are stored. */
export function csvOf(list: Bar[]): string {
  const cell = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
  return ["Step,Change,Level", ...list.map((b) => [b.name, b.total ? "" : String(b.change), String(b.to)].map(cell).join(","))].join("\n");
}

/** `Effect on value` becomes `effect-on-value`. */
export const slug = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
