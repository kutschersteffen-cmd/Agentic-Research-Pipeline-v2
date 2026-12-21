import type { CSSProperties } from "react";
import { FLAT_ORB_CENTER as C, FLAT_ORB_RINGS, type OrbRing } from "../lib/flatOrb";

const point = (r: number, deg: number) => {
  const a = (deg * Math.PI) / 180;
  return [C + r * Math.cos(a), C + r * Math.sin(a)] as const;
};
const arc = (r: number, start: number, length: number) => {
  const [x1, y1] = point(r, start);
  const [x2, y2] = point(r, start + length);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${r} ${r} 0 ${length > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
};

const line = (ring: OrbRing, stroke: string) => ({ fill: "none", stroke, strokeWidth: ring.w, strokeLinecap: "round" as const, opacity: ring.o, vectorEffect: "non-scaling-stroke" as const });

function Ring({ ring, index, working }: { ring: OrbRing; index: number; working: boolean }) {
  const delay = (FLAT_ORB_RINGS.length - 1 - index) * 0.11;
  const dot = ring.agent === undefined ? null : point(ring.r, ring.agent);
  return (
    <g className="ring" style={{ animationDelay: `${delay}s` }}>
      <g className={ring.d ? "spin" : undefined} style={{ "--d": ring.d, animationDirection: ring.dir === -1 ? "reverse" : "normal" } as CSSProperties}>
        {ring.arcs?.map(([s, l]) => <path key={s} d={arc(ring.r, s, l)} {...line(ring, "var(--arp-ink3)")} />)}
        {ring.full && <circle cx={C} cy={C} r={ring.r} {...line(ring, "var(--arp-ink3)")} />}
        {ring.ticks && <circle cx={C} cy={C} r={ring.r} fill="none" stroke="var(--arp-ink3)" strokeWidth={8} strokeDasharray="1.1 7.3" opacity={ring.o} />}
        {working && ring.run?.map(([s, l]) => <path key={`x${s}`} d={arc(ring.r, s, l)} {...line(ring, "var(--arp-run)")} />)}
        {working && dot && (
          <>
            <circle cx={dot[0]} cy={dot[1]} r={8} fill="var(--arp-run)" opacity={0.22} />
            <circle cx={dot[0]} cy={dot[1]} r={5} fill="var(--arp-run)" />
          </>
        )}
      </g>
    </g>
  );
}

/**
 * The landing Orb (spec linear-a-brand, DESIGN.md The Orb): flat broken rings and a tick ring in the inks, assembling from the
 * centre when the page opens, then turning. While an agent works every ring turns 3 times faster and the agent dots and
 * `x` arcs show in the run colour. Motion is CSS only; under reduced motion it is still.
 */
export function FlatOrb({ working = false }: { working?: boolean }) {
  return (
    <svg className={working ? "flat-orb work" : "flat-orb"} viewBox="0 0 600 600" width={340} height={340} aria-hidden="true">
      {FLAT_ORB_RINGS.map((ring, i) => <Ring key={ring.r} ring={ring} index={i} working={working} />)}
      <g>
        <circle cx={C} cy={C} r={15} fill="none" stroke="var(--arp-ink3)" strokeWidth={1} opacity={0.5} vectorEffect="non-scaling-stroke" />
        <circle cx={C} cy={C} r={5} fill="var(--arp-ink)" />
      </g>
    </svg>
  );
}
