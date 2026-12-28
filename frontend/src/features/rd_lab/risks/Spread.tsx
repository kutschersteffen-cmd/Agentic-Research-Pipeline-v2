import type { Category } from "./api";
import { percent, share, topSectors, type Risks } from "./model";
import { Drawing, button, go, riskHref, tip } from "./parts";

const W = 1040, H = 600, LEFT = 56, BOTTOM = H - 46, TOP = 24, RIGHT = W - 30, LETTER = 6.4;
type Point = { i: number; name: string; all: number; above: number; sector: string; there: number; hit: boolean };
type Box = [number, number, number, number];
const apart = (a: Box, b: Box) => a[0] >= b[2] || b[0] >= a[2] || a[1] >= b[3] || b[1] >= a[3];

/** Each risk a point: to the right many companies name it, further up one sector names it far more often than the others. */
export function Spread({ risks, sector, hit }: { risks: Risks; sector: string; hit: (c: Category) => boolean }) {
  const points: Point[] = risks.categories.map((c, i) => {
    const all = share(risks, i), top = sector ? { sector, share: share(risks, i, sector) } : topSectors(risks, i)[0];
    return { i, name: c.name, all, above: top.share - all, sector: top.sector, there: top.share, hit: hit(c) };
  });
  const low = Math.min(0, Math.floor(Math.min(...points.map((p) => p.above)) * 5) / 5), high = Math.max(0.2, Math.ceil(Math.max(...points.map((p) => p.above)) * 5) / 5);
  const x = (v: number) => LEFT + v * (RIGHT - LEFT), y = (v: number) => BOTTOM - ((v - low) / (high - low)) * (BOTTOM - TOP);
  const steps = Array.from({ length: Math.round((high - low) / 0.2) + 1 }, (_, k) => low + k * 0.2);
  return (
    <>
      <Drawing width={W} height={H} min={860} label="Common or special risks">
        {[0, 0.25, 0.5, 0.75, 1].map((v) => <g key={v}><line className="cr-grid" x1={x(v)} x2={x(v)} y1={TOP} y2={BOTTOM} /><text className="cr-small" x={x(v)} y={BOTTOM + 18} textAnchor="middle">{percent(v)}</text></g>)}
        {steps.map((v) => <g key={v}><line className={Math.abs(v) < 1e-9 ? "cr-grid zero" : "cr-grid"} x1={LEFT} x2={RIGHT} y1={y(v)} y2={y(v)} /><text className="cr-small" x={LEFT - 8} y={y(v) + 4} textAnchor="end">{Math.round(v * 100) > 0 && "+"}{String(Math.round(v * 100)).replace("-", "−")}</text></g>)}
        <text className="cr-small" x={RIGHT} y={BOTTOM + 38} textAnchor="end">Share of all companies that name it</text>
        <text className="cr-small" x={LEFT} y="12">Points above the average, {sector || "in the sector that names it most"}</text>
        {points.map((p) => (
          <g key={p.i} className={p.hit ? "cr-point" : "cr-point dim"} {...button(p.name, () => go(riskHref(risks.categories[p.i].key)))} {...tip(p.name, `${percent(p.all)} of all companies`, `${percent(p.there)} in ${p.sector}`)}>
            <circle className="hit" cx={x(p.all)} cy={y(p.above)} r="13" /><circle cx={x(p.all)} cy={y(p.above)} r="5.5" />
          </g>
        ))}
        {labels(points, x, y).map(({ p, at, anchor }) => <text key={p.i} className={p.hit ? "cr-label" : "cr-label dim"} x={at[0]} y={at[1]} textAnchor={anchor}>{p.name}</text>)}
      </Drawing>
      <p className="muted">On the right stand risks that nearly everyone names. At the top stand risks that belong to one sector. Points without room for a name show it when you point at them.</p>
    </>
  );
}

/** Names beside, above or below their point, wherever nothing is in the way; the points that stand out go first. */
function labels(points: Point[], x: (v: number) => number, y: (v: number) => number) {
  const used: Box[] = points.map((p) => [x(p.all) - 7, y(p.above) - 7, x(p.all) + 7, y(p.above) + 7]);
  const out: { p: Point; at: [number, number]; anchor: "start" | "middle" | "end" }[] = [];
  for (const p of [...points].sort((a, b) => Number(b.hit) - Number(a.hit) || Math.abs(b.above) - Math.abs(a.above))) {
    const wide = p.name.length * LETTER, cx = x(p.all), cy = y(p.above);
    const spots: [number, number, "start" | "middle" | "end", number][] = [[cx + 10, cy + 4, "start", 0], [cx - 10, cy + 4, "end", wide], [cx, cy - 11, "middle", wide / 2], [cx, cy + 21, "middle", wide / 2]];
    for (const [tx, ty, anchor, back] of spots) {
      const box: Box = [tx - back, ty - 11, tx - back + wide, ty + 3];
      if (box[0] > LEFT + 2 && box[2] < W && used.every((u) => apart(box, u))) { used.push(box); out.push({ p, at: [tx, ty], anchor }); break; }
    }
  }
  return out;
}
