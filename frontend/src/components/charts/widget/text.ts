/** Text that fits: widths in the font of the widget charts (14 px, widgets.css), and axis ticks. */

const context = document.createElement("canvas").getContext("2d");
if (context) context.font = "14px Geist, system-ui, sans-serif";

/** Width in pixels; a rough guess where there is no canvas (jsdom). */
export const textWidth = (text: string) => context?.measureText(text).width ?? text.length * 7;

export function cut(text: string, max: number): string {
  if (textWidth(text) <= max) return text;
  let kept = text;
  while (kept.length > 2 && textWidth(`${kept}…`) > max) kept = kept.slice(0, -1);
  return `${kept.trim()}…`;
}

/** The text on as few lines as it needs, at most `most`; what does not fit is cut at the end of the last one. */
export function wrapped(text: string, max: number, most: number): string[] {
  const lines: string[] = [];
  let words = text.split(/\s+/).filter(Boolean);
  while (words.length && lines.length < most) {
    let n = lines.length === most - 1 ? words.length : 1;
    if (n === 1) while (n < words.length && textWidth(words.slice(0, n + 1).join(" ")) <= max) n += 1;
    lines.push(cut(words.slice(0, n).join(" "), max));
    words = words.slice(n);
  }
  return lines;
}

/** The text on one line, or on two when it is too long, each cut to `max`. */
export const twoLines = (text: string, max: number): string[] => (textWidth(text) <= max ? [text] : wrapped(text, max, 2));

export const isCut = (text: string, max: number) => twoLines(text, max).some((line) => line.endsWith("…"));

/** Round numbers from `from` or just below it to `to` or just above it; at least two, so an axis always has a length. */
export function ticks(to: number, from = 0): number[] {
  const range = to - from || 1;
  const power = 10 ** Math.floor(Math.log10(range));
  const step = (range / power <= 2 ? 0.5 : range / power <= 5 ? 1 : 2) * power;
  const first = Math.floor(from / step);
  const last = Math.max(Math.ceil(to / step - 0.001), first + 1);
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

export const percent = (part: number, whole: number) => `${((100 * part) / (whole || 1)).toFixed(1)}%`;
