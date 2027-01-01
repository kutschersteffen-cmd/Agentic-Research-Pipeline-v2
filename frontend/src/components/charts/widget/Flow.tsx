import { useState, type KeyboardEvent } from "react";
import "../../../styles/flow.css";
import { Svg } from "./marks";
import { textWidth } from "./text";
import { ChartPlace } from "./WidgetChart";

/** A flow from one company over its businesses to what counts: bars of the height of their share, bands between them. Pointing at a bar
 * or a band lights up what belongs to it; a click keeps that. Drawn at the real width, wrapped in `paletteStyle("App")` by its page. */

export type Outcome = "fully" | "partly" | "no";
export type FlowBusiness = { name: string; revenue: string; amount: number; outcome: Outcome };

const OUTCOMES: { id: Outcome; name: string; color: number }[] = [
  { id: "fully", name: "Counts", color: 0 },
  { id: "partly", name: "Counts partly", color: 3 },
  { id: "no", name: "Does not count", color: 5 },
];
export const outcomeName = (id: Outcome) => OUTCOMES.find((o) => o.id === id)!.name;

/** The order of the flow and of its file: by outcome, then the largest amount first. */
export const flowOrder = (list: FlowBusiness[]): FlowBusiness[] =>
  [...list].sort((a, b) => OUTCOMES.findIndex((o) => o.id === a.outcome) - OUTCOMES.findIndex((o) => o.id === b.outcome) || b.amount - a.amount);

/** A share in whole percent; "<1 %" when it is above 0 and below 1. */
const sharePct = (part: number, whole: number) => {
  const pct = (100 * part) / (whole || 1);
  return pct > 0 && pct < 1 ? "<1 %" : `${Math.round(pct)} %`;
};

export const BAR = 10, LINE = 16;
const GAP = 6, BETWEEN = 6, MIN = 2;
type Node = { id: string; parts: number[]; x: number; y: number; h: number; color: string; strong: string[]; soft: string[]; tip: string; label: string; side: boolean; anchor: number };

/** The text in as many lines as it needs; a word wider than the line is broken. */
export function wrap(text: string, max: number): string[] {
  const out: string[] = [];
  let line = "";
  for (let word of text.split(/\s+/).filter(Boolean)) {
    if (line && textWidth(`${line} ${word}`) <= max) { line += ` ${word}`; continue; }
    if (line) { out.push(line); line = ""; }
    while (textWidth(word) > max && word.length > 1) {
      let n = word.length - 1;
      while (n > 1 && textWidth(word.slice(0, n)) > max) n -= 1;
      out.push(word.slice(0, n));
      word = word.slice(n);
    }
    line = word;
  }
  if (line) out.push(line);
  return out.length ? out : [""];
}
const labelHeight = (n: Pick<Node, "strong" | "soft">) => (n.strong.length + n.soft.length) * LINE + 2;
export const link = (x0: number, y0: number, x1: number, y1: number, h: number) => { const m = (x0 + x1) / 2; return `M${x0},${y0}C${m},${y0} ${m},${y1} ${x1},${y1}V${y1 + h}C${m},${y1 + h} ${m},${y0 + h} ${x0},${y0 + h}Z`; };

/** The places of the bars. Below 480 px the company is a heading over its businesses, so two columns are enough. */
function layout(width: number, company: string, list: FlowBusiness[]) {
  const phone = width < 480;
  const total = list.reduce((a, b) => a + b.amount, 0);
  const outcomes = OUTCOMES.filter((o) => list.some((b) => b.outcome === o.id));
  const outWidth = Math.ceil(Math.max(...outcomes.map((o) => textWidth(o.name)), textWidth("100 %")));
  const xOut = phone ? width - BAR : width - BAR - outWidth - 12;
  const xBusiness = phone ? 0 : Math.round(xOut * 0.4);
  const businessMax = Math.max(60, phone ? Math.floor((width - 2 * BAR - 24) / 2) : xOut - xBusiness - BAR - 20);
  const heading = phone ? wrap(company, width) : [];
  const top = phone ? heading.length * LINE + 14 : 4;
  const boxes = list.map((b) => ({ strong: wrap(b.name, businessMax), soft: wrap(b.revenue, businessMax) }));
  const companyLines = phone ? [] : wrap(company, Math.max(40, xBusiness - BAR - 16));
  const gaps = GAP * (list.length - 1);
  const needed = top + 4 + gaps + boxes.reduce((a, b) => a + labelHeight(b), 0);
  let height = Math.max(phone ? 440 : 360, needed + 110, companyLines.length * LINE + 8);
  const spare = height - top - 4 - gaps;
  let [low, high] = [0, total > 0 ? spare / total : 0];
  const slots = (k: number) => list.map((b, i) => Math.max(labelHeight(boxes[i]), Math.max(MIN, b.amount * k)));
  for (let n = 0; n < 40; n += 1) { const k = (low + high) / 2; if (slots(k).reduce((a, s) => a + s, 0) > spare) high = k; else low = k; }
  const k = low, slot = slots(k);
  let y = top;
  const businesses: Node[] = list.map((b, i) => {
    const h = Math.max(MIN, b.amount * k), outcome = OUTCOMES.find((o) => o.id === b.outcome)!;
    const node: Node = { id: `b${i}`, parts: [i], x: xBusiness, y: y + (slot[i] - h) / 2, h, color: `var(--c${outcome.color})`, ...boxes[i], side: false, anchor: y + slot[i] / 2,
      tip: `${b.name}\n${b.revenue}\n${outcome.name}`, label: `${b.name}, ${b.revenue}, ${outcome.name}` };
    y += slot[i] + GAP;
    return node;
  });
  const own: Node = (() => {
    const h = Math.max(MIN, businesses.reduce((a, n) => a + n.h, 0)), mid = (businesses[0].y + businesses[businesses.length - 1].y + businesses[businesses.length - 1].h) / 2;
    const half = Math.max(h, labelHeight({ strong: companyLines, soft: [] })) / 2;
    return { id: "company", parts: list.map((_, i) => i), x: 0, y: mid - h / 2, h, color: "var(--arp-ink2)", strong: companyLines, soft: [], side: false,
      anchor: Math.min(Math.max(mid, half), height - half), tip: company, label: company };
  })();
  const stack = new Map<Outcome, number>();
  const outBoxes = outcomes.map((o) => {
    const parts = list.flatMap((b, i) => (b.outcome === o.id ? [i] : []));
    const h = Math.max(MIN, parts.reduce((a, i) => a + businesses[i].h, 0)), value = parts.reduce((a, i) => a + list[i].amount, 0);
    return { o, parts, h, text: sharePct(value, total) };
  });
  const room = outBoxes.reduce((a, b) => a + Math.max(2 * LINE + 2, b.h), 0);
  const gap = Math.max(BETWEEN, (height - 8 - room) / outBoxes.length);
  let out = gap / 2;
  const ends: Node[] = outBoxes.map(({ o, parts, h, text }) => {
    const slotH = Math.max(2 * LINE + 2, h);
    const node: Node = { id: o.id, parts, x: xOut, y: out + (slotH - h) / 2, h, color: `var(--c${o.color})`, strong: [o.name], soft: [text], side: phone, anchor: out + slotH / 2,
      tip: `${o.name}\n${text} of the sum`, label: `${o.name}, ${text}` };
    stack.set(o.id, node.y);
    out += slotH + gap;
    return node;
  });
  height = Math.max(height, out - gap / 2 + 4);
  const links = businesses.flatMap((n, i) => {
    const end = ends.find((e) => e.parts.includes(i))!, offset = stack.get(list[i].outcome)!;
    stack.set(list[i].outcome, offset + n.h);
    return [
      ...(phone ? [] : [{ i, color: n.color, tip: n.tip, d: link(BAR, own.y + businesses.slice(0, i).reduce((a, m) => a + m.h, 0), n.x, n.y, n.h) }]),
      { i, color: n.color, tip: n.tip, d: link(n.x + BAR, n.y, end.x, offset, n.h) },
    ];
  });
  return { phone, height, nodes: phone ? [...businesses, ...ends] : [own, ...businesses, ...ends], links, heading };
}

const focusVisible = (el: Element) => { try { return el.matches(":focus-visible"); } catch { return true; } };

export function Flow({ company, businesses }: { company: string; businesses: FlowBusiness[] }) {
  const list = flowOrder(businesses);
  const [over, setOver] = useState<number[] | null>(null);
  const [kept, setKept] = useState<string | null>(null);
  return <ChartPlace scrolls>{(width) => {
    const { phone, height, nodes, links, heading } = layout(width, company, list);
    const lit = over ?? nodes.find((n) => n.id === kept)?.parts ?? null;
    const dim = (parts: number[]) => (lit && !parts.some((p) => lit.includes(p)) ? true : undefined);
    const keys = (e: KeyboardEvent<SVGGElement>, id: string) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setKept(kept === id ? null : id); return; }
      if (e.key === "Escape") { setKept(null); return; }
      const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      const all = [...e.currentTarget.ownerSVGElement!.querySelectorAll<SVGGElement>(".sk-node")];
      if (step) { e.preventDefault(); all[all.indexOf(e.currentTarget) + step]?.focus(); }
    };
    const start = nodes.some((n) => n.id === kept) ? kept : nodes[0].id;
    return (
      <Svg title={`${company}: revenue by business and by what counts`} width={width} height={height}>
        <g onPointerLeave={() => setOver(null)}>
          {links.map((l, n) => <path key={n} className="sk-link" d={l.d} fill={l.color} data-dim={dim([l.i])} data-lit={lit?.includes(l.i) || undefined} data-tip={l.tip} onPointerEnter={() => setOver([l.i])} />)}
          {phone && heading.map((line, i) => <text key={i} className="sk-head" x={0} y={12 + i * LINE}>{line}</text>)}
          {nodes.map((n) => {
            const side = n.side, lines = [...n.strong, ...n.soft], top = n.anchor - (lines.length * LINE) / 2, x = side ? n.x - 8 : n.x + BAR + 8;
            const wide = Math.max(...lines.map(textWidth)) + 24, height = Math.max(n.h, labelHeight(n), 28);
            return (
              <g key={n.id} className="sk-node" role="button" tabIndex={n.id === start ? 0 : -1} aria-pressed={kept === n.id} aria-label={n.label} data-dim={dim(n.parts)}
                onPointerEnter={() => setOver(n.parts)} onFocus={(e) => focusVisible(e.currentTarget) && setOver(n.parts)} onBlur={() => setOver(null)}
                onClick={() => { setKept(kept === n.id ? null : n.id); setOver(null); }} onKeyDown={(e) => keys(e, n.id)}>
                <rect className="wg-hit" x={side ? n.x - wide : n.x - 4} y={Math.min(n.y, n.anchor - height / 2)} width={wide + 14} height={height} data-tip={n.tip} />
                <rect className="sk-bar" x={n.x} y={n.y} width={BAR} height={n.h} rx={2} fill={n.color} pointerEvents="none" />
                {lines.map((line, i) => (
                  <text key={i} className={i < n.strong.length ? "wg-name sk-strong" : "wg-name sk-soft"} x={x} y={top + i * LINE + 12} textAnchor={side ? "end" : "start"}>{line}</text>
                ))}
              </g>
            );
          })}
        </g>
      </Svg>
    );
  }}</ChartPlace>;
}
