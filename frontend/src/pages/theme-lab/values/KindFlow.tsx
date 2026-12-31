import { useState } from "react";
import { BAR, LINE, link, wrap } from "../../../components/charts/widget/Flow";
import { Svg } from "../../../components/charts/widget/marks";
import { textWidth } from "../../../components/charts/widget/text";
import { ChartPlace } from "../../../components/charts/widget/WidgetChart";
import { DECIDED_BY, KINDS } from "./kinds";
import type { ClassifiedCompany } from "./valuesApi";

/** From the role of a company over its kind to the value that decided it: bars as high as the number of companies, bands between them. */

const MIN = 2, GAP = 6;
type Node = { id: string; col: number; name: string; count: number; color: string; lines: string[]; x: number; y: number; h: number; slot: number; slotY: number };
type Band = { from: string; to: string; count: number; color: string; text: string };

const ROLES = ["Makes it", "Supplies parts", "Runs it", "Holds a stake or is a partner", "Develops it", "Not named"];
const plural = (n: number) => `${n} ${n === 1 ? "company" : "companies"}`;

/** The nodes and bands of a list of companies. */
export function flowOf(companies: ClassifiedCompany[]) {
  const count = (pick: (c: ClassifiedCompany) => string) => { const m = new Map<string, number>(); for (const c of companies) m.set(pick(c), (m.get(pick(c)) ?? 0) + 1); return m; };
  const roles = count((c) => c.role), kinds = count((c) => c.kind), by = count((c) => c.decided_by);
  const roleIds = [...ROLES.filter((r) => roles.has(r)), ...[...roles.keys()].filter((r) => !ROLES.includes(r))];
  const columns = [
    roleIds.map((id) => ({ id: `role:${id}`, name: id, count: roles.get(id)!, color: "var(--arp-ink2)" })),
    KINDS.filter((k) => kinds.has(k.id)).map((k) => ({ id: `kind:${k.id}`, name: k.name, count: kinds.get(k.id)!, color: `var(--c${k.color})` })),
    (Object.keys(DECIDED_BY) as (keyof typeof DECIDED_BY)[]).filter((d) => by.has(d)).map((d) => ({ id: `by:${d}`, name: DECIDED_BY[d], count: by.get(d)!, color: "var(--arp-ink2)" })),
  ];
  const bands: Band[] = [];
  for (const role of roleIds) {
    for (const k of KINDS) {
      const n = companies.filter((c) => c.role === role && c.kind === k.id).length;
      if (n) bands.push({ from: `role:${role}`, to: `kind:${k.id}`, count: n, color: `var(--c${k.color})`, text: `${role}, ${k.name}: ${plural(n)}` });
    }
  }
  for (const k of KINDS) {
    for (const d of Object.keys(DECIDED_BY) as (keyof typeof DECIDED_BY)[]) {
      const n = companies.filter((c) => c.kind === k.id && c.decided_by === d).length;
      if (n) bands.push({ from: `kind:${k.id}`, to: `by:${d}`, count: n, color: `var(--c${k.color})`, text: `${k.name}, decided by ${DECIDED_BY[d].toLowerCase()}: ${plural(n)}` });
    }
  }
  return { columns, bands };
}

/** The places of the bars. Below 560 px the third column is left out. */
function layout(width: number, companies: ClassifiedCompany[]) {
  const phone = width < 560, { columns: all, bands: every } = flowOf(companies);
  const columns = phone ? all.slice(0, 2) : all, bands = phone ? every.filter((b) => b.to.startsWith("kind:")) : every;
  const last = columns.length - 1, reserve = phone ? 0 : Math.ceil(Math.max(...columns[last].map((n) => textWidth(n.name)), 30)) + 24;
  const xs = columns.map((_, c) => (c === last ? width - BAR - reserve : Math.round(((width - BAR - reserve) * c) / last)));
  const text = (c: number) => (c === last ? (phone ? Math.floor((width - 2 * BAR - 24) / 2) : reserve - 14) : Math.max(60, Math.floor(((xs[c + 1] ?? width) - xs[c]) * 0.5) - 20));
  const nodes: Node[] = columns.flatMap((col, c) => col.map((n) => ({ ...n, col: c, lines: [...wrap(n.name, text(c)), String(n.count)], x: xs[c], y: 0, h: 0, slot: 0, slotY: 0 })));
  const labelH = (n: Node) => n.lines.length * LINE + 2;
  const total = companies.length || 1, per = columns.map((_, c) => nodes.filter((n) => n.col === c));
  const need = Math.max(...per.map((col) => col.reduce((a, n) => a + labelH(n), 0) + GAP * (col.length - 1)));
  let height = Math.max(phone ? 360 : 300, need + 100);
  let [low, high] = [0, height / total];
  const used = (k: number) => Math.max(...per.map((col) => col.reduce((a, n) => a + Math.max(labelH(n), Math.max(MIN, n.count * k)), 0) + GAP * (col.length - 1)));
  for (let i = 0; i < 40; i += 1) { const k = (low + high) / 2; if (used(k) > height) high = k; else low = k; }
  for (const col of per) {
    const slots = col.map((n) => Math.max(labelH(n), Math.max(MIN, n.count * low)));
    const gap = Math.max(GAP, (height - slots.reduce((a, s) => a + s, 0)) / col.length);
    let y = gap / 2;
    col.forEach((n, i) => { n.slot = slots[i]; n.slotY = y; n.h = Math.max(MIN, n.count * low); n.y = y + (slots[i] - n.h) / 2; y += slots[i] + gap; });
    height = Math.max(height, y - gap / 2 + 4);
  }
  const out = new Map<string, number>(), into = new Map<string, number>();
  const paths = bands.map((b) => {
    const from = nodes.find((n) => n.id === b.from)!, to = nodes.find((n) => n.id === b.to)!, h = b.count * low;
    const y0 = from.y + (out.get(b.from) ?? 0), y1 = to.y + (into.get(b.to) ?? 0);
    out.set(b.from, (out.get(b.from) ?? 0) + h);
    into.set(b.to, (into.get(b.to) ?? 0) + h);
    return { ...b, d: link(from.x + BAR, y0, to.x, y1, Math.max(h, 0.5)) };
  });
  return { phone, height, nodes, paths, last };
}

export function KindFlow({ companies }: { companies: ClassifiedCompany[] }) {
  const [over, setOver] = useState<string | null>(null);
  return (
    <>
      <ChartPlace scrolls>{(width) => {
        const { phone, height, nodes, paths, last } = layout(width, companies);
        const dim = (b: { from: string; to: string }) => (over && b.from !== over && b.to !== over ? true : undefined);
        return (
          <Svg title="From the role of a company over its kind to the value that decided it" width={width} height={height}>
            <g onPointerLeave={() => setOver(null)}>
              {paths.map((b, i) => <path key={i} className="sk-link" d={b.d} fill={b.color} data-dim={dim(b)} data-lit={over && !dim(b) ? true : undefined} data-tip={b.text} />)}
              {nodes.map((n) => {
                const side = phone && n.col === last, x = side ? n.x - 8 : n.x + BAR + 8, top = n.slotY + n.slot / 2 - (n.lines.length * LINE) / 2;
                const wide = Math.max(...n.lines.map(textWidth)) + 24;
                return (
                  <g key={n.id} className="sk-node" data-dim={over && over !== n.id && !paths.some((b) => (b.from === over && b.to === n.id) || (b.to === over && b.from === n.id)) ? true : undefined}
                    onPointerEnter={() => setOver(n.id)}>
                    <rect className="wg-hit" x={side ? n.x - wide : n.x - 4} y={n.slotY} width={wide + 14} height={n.slot} data-tip={`${n.name}\n${plural(n.count)}`} />
                    <rect className="sk-bar" x={n.x} y={n.y} width={BAR} height={n.h} rx={2} fill={n.color} pointerEvents="none" />
                    {n.lines.map((line, i) => (
                      <text key={i} className={i < n.lines.length - 1 ? "wg-name sk-strong" : "wg-name sk-soft"} x={x} y={top + i * LINE + 12} textAnchor={side ? "end" : "start"}>{line}</text>
                    ))}
                  </g>
                );
              })}
            </g>
          </Svg>
        );
      }}</ChartPlace>
      <ul className="tl-sr">{flowOf(companies).bands.map((b) => <li key={`${b.from}>${b.to}`}>{b.text}</li>)}</ul>
    </>
  );
}

