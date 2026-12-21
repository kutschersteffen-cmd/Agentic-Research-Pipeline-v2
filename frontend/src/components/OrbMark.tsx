export type MarkSize = 16 | 24 | 56;

const C = 12;
const point = (r: number, deg: number) => {
  const a = (deg * Math.PI) / 180;
  return `${(C + r * Math.cos(a)).toFixed(2)} ${(C + r * Math.sin(a)).toFixed(2)}`;
};
const arc = (r: number, from: number, to: number) => `M${point(r, from)}A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${point(r, to)}`;

// Geometry from docs/superpowers/specs/assets/linear-a-brand/marks.json, smallMark.
const OUTER_R = 10.25;
const OUTER = [arc(OUTER_R, 15, 165), arc(OUTER_R, 195, 345)];
const INNER = [arc(6.4, -70, 110), arc(6.4, 150, 250)];
const DOT = point(OUTER_R, -50).split(" ").map(Number);

/**
 * The Orb as a small flat mark (DESIGN.md, The agent mark): two broken rings and a core. Idle it is ink; while an
 * agent works the inner ring turns and the core and the agent dot take the run colour. Never amber.
 * With a `label` the drawing is an image; without one it is decoration for screen readers.
 */
export function OrbMark({ size, working = false, label, className }: { size: MarkSize; working?: boolean; label?: string; className?: string }) {
  const strokeWidth = Math.max((1.5 * 24) / size, 0.75);
  const line = (d: string, stroke: string) => <path key={d} d={d} fill="none" stroke={stroke} strokeWidth={strokeWidth} strokeLinecap="round" />;
  const fill = working ? "var(--arp-run)" : "var(--arp-ink)";
  const a11y = label ? { role: "img", "aria-label": label } : { "aria-hidden": true as const };
  return (
    <svg className={[className, working && "work"].filter(Boolean).join(" ") || undefined} viewBox="0 0 24 24" width={size} height={size} {...a11y}>
      {OUTER.map((d) => line(d, "var(--arp-ink)"))}
      <g className="turn">{INNER.map((d) => line(d, "var(--arp-ink2)"))}</g>
      <circle cx={C} cy={C} r={2.5} fill={fill} />
      {working && <circle cx={DOT[0]} cy={DOT[1]} r={1.9} fill="var(--arp-run)" />}
    </svg>
  );
}
